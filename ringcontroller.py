#!/micropython
# -*- coding: utf-8 -*-
#
# Copyright 2020-2026 by Ichiro Furusato. All rights reserved. This file is part
# of the Robot Operating System project, released under the MIT License.
#
# author:   Ichiro Furusato
# created:  2026-02-09
# modified: 2026-12-15

import sys
import time
from machine import Timer
import math, random
from colorama import Fore, Style

from smart_button import SmartButton
from simple_button import SimpleButton
from pixel import Pixel
from pixel_state import PixelState
from controller import Controller
from logger import Logger, Level
from colors import *

class RingController(Controller):
    '''
    An implementation connected to a NeoPixel ring.
    '''
    def __init__(self, config, level=Level.INFO):
        self._log = Logger('ring-ctrl', level=level)
        # fluctuation support .........................
        self._btn_dimmer       = None
        self._global_filter    = 1.0
        self._filter_direction = 1
        self._filter_phase     = 0.0  # For the "sine-like" fluctuation
        self._is_ramping       = False
        self._btn_on           = None
        self._mode_pending     = False
        self._off_pending      = False
        # candlelight support .........................
        self._candle_active      = False
        self._candle_stops       = [ COLOR_EMBERS, COLOR_TANGERINE, COLOR_ORANGE, COLOR_AMBER ]
        self._candle_scale       = 0.8   # overall brightness, 0.0 to 1.0
        self._candle_floor       = 8     # minimum non-zero channel value, before ring brightness
        self._candle_interval_ms = 90    # sets the animation speed of the flame, larger numbers for slower.
        self._candle_damping     = 0.9   # fraction of previous drift carried into each update, affects pace
        self._candle_coupling    = 0.2   # pull toward the average of neighbouring pixels
        self._candle_restore     = 0.02  # pull toward the center heat
        self._candle_centre      = 0.6   # heat level each pixel drifts back toward
        self._candle_turbulence  = 0.08  # size of the random change per update
        self._candle_elapsed     = 0     # ms accumulated since the last update
        # establish modes 
        self._current_mode_index = -1
        self._modes = []
        self._umodes = [] # unused modes
        self._register_modes()
        # let's go...
        super().__init__(config)
        self._ring_count = 8
        if self._ring_count is None:
            raise ValueError('ring count is undefined.')
        elif self._ring_count == 0:
            raise ValueError('ring count is 0.')
        # rotation
        self._ring_offset      = 0
        self._rotate_direction = 1 # 1 or -1
        self._enable_rotate    = False
        self._rotate_pending   = False # flag for deferred execution
        self._ring_model = [PixelState() for _ in range(self._ring_count)]
        # theme
        self._enable_theme     = False
        self._pulse_steps      = 60 # was 40
        self._theme_pending    = False # flag for deferred execution
        self._theme_target_pixels = 12 # default
        self._all  = Color.all_colors()
        self._cool = [ COLOR_BLUE, COLOR_CYAN, COLOR_DARK_BLUE, COLOR_DARK_CYAN,
                       COLOR_CORNFLOWER, COLOR_INDIGO, COLOR_VIOLET, COLOR_DEEP_CYAN,
                       COLOR_PURPLE, COLOR_SKY_BLUE ]
        self._warm = [ COLOR_RED, COLOR_DARK_RED, COLOR_TANGERINE, COLOR_EMBERS, COLOR_MANDARIN, COLOR_ORANGE, COLOR_TANGERINE, COLOR_EMBERS ]
        self._embers = [ COLOR_DARK_RED, COLOR_DARKNESS, COLOR_TANGERINE, COLOR_EMBERS, COLOR_RED, COLOR_CANDLELIGHT, COLOR_GLOW, COLOR_TANGERINE, COLOR_EMBERS ]
        self._candle = [ COLOR_DARKNESS, COLOR_CANDLELIGHT, COLOR_DARKNESS, COLOR_GLOW, COLOR_CANDLELIGHT ]
        self._fire = [ COLOR_RED, COLOR_DARK_RED, COLOR_TANGERINE ]
        self._wild = [ COLOR_MAGENTA, COLOR_DARK_MAGENTA, COLOR_CORNFLOWER, COLOR_INDIGO, COLOR_RED,
                       COLOR_VIOLET, COLOR_PINK, COLOR_FUCHSIA, COLOR_PURPLE, COLOR_SKY_BLUE,
                       COLOR_WHITE, COLOR_APPLE, COLOR_EMERALD, COLOR_TANGERINE, COLOR_AMBER ]
        self._grey = [ COLOR_WHITE, COLOR_GREY_0, COLOR_GREY_1, COLOR_GREY_2, COLOR_GREY_3,
                       COLOR_GREY_4, COLOR_GREY_5, COLOR_GREY_6, COLOR_GREY_7 ]
        self._forest = [ COLOR_BROWN, COLOR_GREEN, COLOR_DARK_GREEN, COLOR_CUCUMBER, 
                       COLOR_EMERALD, COLOR_MELON, COLOR_MUSTARD, COLOR_PEAR ]
        self._dark = [ COLOR_DARK_RED, COLOR_DARK_GREEN, COLOR_DARK_BLUE, COLOR_DARK_CYAN,
                       COLOR_DARK_MAGENTA, COLOR_DARK_YELLOW, COLOR_PURPLE ]

        self._palettes = {
            'all':  self._all,
            'cool': self._cool,
            'warm': self._warm,
            'embers': self._embers,
            'candle': self._candle,
            'fire': self._fire,
            'wild': self._wild,
            'grey': self._grey,
            'forest': self._forest,
            'dark': self._dark
        }
        self._ring_brightness = 0.33  # default: 0.33
        self._ring = self._create_ring()
        self.reset_ring()
        self._last_update_ts  = self._get_time()
        self._ring_timer_hz = 24
        self._ring_timer = self._create_ring_timer()
        self._pixel.set_color(0, COLOR_BLACK)
        self._log.info('ready.')
        # ready

    def _on_button(self, gpio, state):
        if not state: # button up
            self._mode_pending = True

    def _run_mode(self):
        self._candle_active = False
        self._global_filter = 1.0  # reset the brightness filter to full (1.0)
        self._filter_phase = 0.0   # reset phase so next ramp starts at peak
        self._ring_offset = 0
        # increment index and wrap around based on current list size
        self._current_mode_index = (self._current_mode_index + 1) % len(self._modes)
        # execute all commands for the current mode
        commands = self._modes[self._current_mode_index]
        self._log.info('interface: cycling to mode {}'.format(self._current_mode_index))
        if callable(commands):
            commands()
        else:
            for cmd in commands:
                self.process(cmd)
                time.sleep_ms(10)
        self._update_ring()
        self._log.info("set mode: {}".format(self._current_mode_index))

    def _off_button_handler(self, gpio, event):
        '''Triggered by SmartButton (Off/Dimmer).'''
        self._is_ramping = False
        if event == 'double':
            self._off_pending = True
        elif event == 'up':
            # stop ramping and lock the current brightness
            self._update_ring()

    def _run_off(self):
        self._candle_active = False
        # kill ramping and turn everything off
        self.process('theme off')
        self.process('rotate off')
        self.process('pixel off')
        time.sleep(1)
        self.reset_ring()

    def x_off_button_handler(self, pin, event):
        if event == 'double':
            self.reset_ring()
            print("off (double-click)")
        elif event == 'hold':
            self._is_ramping = True
        elif event == 'up':
            self._is_ramping = False

    def _off_button(self, gpio, state):
        if not state: # button up
            self.reset_ring()
            print("off")

    def _start_services(self):
        '''
        right button: dimmer (hold) + ring off (double-click)
        left button:  standard "on" functionality
        '''
        self._log.info(Fore.MAGENTA + 'starting services…' + Style.RESET_ALL)
        super()._start_services()
        self._btn_dimmer = SmartButton(4, self._off_button_handler)
        self._btn_on  = SimpleButton(5, self._on_button) # assuming original behavior for ON
        self._log.info(Fore.MAGENTA + 'services started.' + Style.RESET_ALL)

    @property
    def ring(self):
        return self._ring

    def _create_ring(self):
        _ring_pin   = 44
        _ring = Pixel(pin=_ring_pin, pixel_count=self._ring_count, color_order='GRB', brightness=self._ring_brightness)
        self._log.info('NeoPixel ring with {} pixels configured on pin {}'.format(self._ring_count, _ring_pin))
        _ring.set_color(3, COLOR_TANGERINE)
        time.sleep_ms(100)
        _ring.set_color(0, COLOR_BLACK)
        return _ring

    def _create_ring_timer(self):
        _ring_timer = Timer(1)
        _ring_timer.init(freq=self._ring_timer_hz, mode=Timer.PERIODIC, callback=self._action)
        return _ring_timer

    # candlelight animation ┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈

    def candlelight(self):
        self.process('rotate off')
        self.process('theme off')
        self._candle_heat = [random.random() for _ in range(self._ring_count)]
        self._candle_drift = [0.0 for _ in range(self._ring_count)]
        self._candle_elapsed = 0
        self._candle_active = True
        self._candle_step()

    def _candle_step(self):
        n = self._ring_count
        heat = self._candle_heat
        new_heat = []
        new_drift = []
        for i in range(n):
            neighbours = (heat[(i - 1) % n] + heat[(i + 1) % n]) / 2
            d = self._candle_drift[i] * self._candle_damping
            d += (neighbours - heat[i]) * self._candle_coupling
            d += (self._candle_centre - heat[i]) * self._candle_restore
            d += (random.random() - 0.5) * self._candle_turbulence
            new_heat.append(max(0.0, min(1.0, heat[i] + d)))
            new_drift.append(d)
        self._candle_heat = new_heat
        self._candle_drift = new_drift
        for i in range(n):
            r, g, b = self._candle_colour(new_heat[i])
            self._ring_model[i].color = (self._candle_floor_channel(r), self._candle_floor_channel(g), self._candle_floor_channel(b))
        self._update_ring()

    def _candle_colour(self, heat):
        stops = self._candle_stops
        pos = heat * (len(stops) - 1)
        i = min(int(pos), len(stops) - 2)
        f = pos - i
        a = stops[i].rgb
        b = stops[i + 1].rgb
        return tuple(int((a[c] + (b[c] - a[c]) * f) * self._candle_scale) for c in range(3))

    def _candle_floor_channel(self, value):
        if value == 0:
            return 0
        return max(value, self._candle_floor)

    # mode definitions ┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈

    def _register_modes(self):
        '''
        Defines the available light modes. 
        Add new modes by appending a list of process commands.
        '''
        self._modes.append(self.candlelight) # mode 0: driven directly, not by commands

        self._modes.append([ # mode 1: one static embers .......................
            'rotate off',
            'theme off',
            'ring 1 darkness',    # left
            'ring 2 darkness',    # back-left
            'ring 3 candlelight', # back
            'ring 4 darkness',    # back-right
            'ring 5 darkness',    # right
            'ring 6 darkness',    # front-right
            'ring 7 darkness',    # front 
            'ring 8 darkness',    # front-left
            'theme on',
        ])

        self._modes.append([ # mode 2: one static embers .......................
            'rotate off',
            'theme off',
            'ring 1 darkness',    # left
            'ring 2 darkness',    # back-left
            'ring 3 embers',      # back
            'ring 4 darkness',    # back-right
            'ring 5 darkness',    # right
            'ring 6 darkness',    # front-right
            'ring 7 darkness',    # front 
            'ring 8 darkness',    # front-left
            'theme on',
        ])

        self._modes.append([ # mode 3: dynamic candlelight ..........................
            'theme candle 4', 
            'theme hz 17', 
            'theme on', 
            'rotate hz 1', 
            'rotate on',
        ])

        self._modes.append([ # mode 4: static embers/tangering .................
            'rotate off',
            'theme off',
            'ring 1 embers',      # left
            'ring 2 tangerine',   # back-left
            'ring 3 orange',      # back
            'ring 4 tangerine',   # back-right
            'ring 5 embers',      # right
            'ring 6 darkness',    # front-right
            'ring 7 darkness',    # front 
            'ring 8 darkness',    # front-left
            'theme on',
        ])

        self._modes.append([ # mode 5: static dark oranges .....................
            'theme off', 
            'rotate off', 
            'ring 1 orange', 
            'ring 2 tangerine', 
            'ring 3 red', 
            'ring 4 tangerine', 
            'ring 5 orange', 
            'ring 6 tangerine', 
            'ring 7 orange', 
            'ring 8 tangerine'
        ])

        self._modes.append([ # mode 6: dynamic embers ..........................
            'theme embers 8', 
            'theme hz 12', 
            'theme on', 
            'rotate hz 2', 
            'rotate on',
        ])

        self._modes.append([ # mode 7: dynamic warm ............................
            'theme warm 8', 
            'theme hz 9', 
            'theme on', 
            'rotate hz 5', 
            'rotate on'
        ])

        self._umodes.append([ # mode 8: dynamic forest ..........................
            'theme forest 8', 
            'theme hz 4', 
            'theme on', 
            'rotate hz 3', 
            'rotate on'
        ])

        self._umodes.append([ # mode 9: dynamic cool ............................
            'rotation off',
            'theme cool 8', 
            'theme hz 3', 
            'theme on'
        ])

        self._umodes.append([ # mode 10 ......................
            'theme wild 8', 
            'theme on', 
            'rotate hz 30', 
            'rotate on'
        ])

    # ring processing ┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈

    def reset_ring(self):
        for pixel in self._ring_model:
            pixel.reset()
        self._update_ring()

    def _rotate_ring(self, shift=1):
        if abs(shift) > self._ring_count:
            raise ValueError('shift value outside of bounds.')
        shift *= self._rotate_direction
        self._ring_offset = (self._ring_offset + shift) % self._ring_count
        self._update_ring()

    def x_update_ring(self):
        # Access the hardware controller (Pixel class instance)
        # and the underlying neopixel object directly
        hw_neopixel = self._ring._neopixel

        for index in range(self._ring_count):
            rotated_index = int((index - self._ring_offset) % self._ring_count)

            # PixelState.color is already a tuple (r, g, b)
            r, g, b = self._ring_model[rotated_index].color

            # Apply filter and clamp
            f_r = max(0, min(255, int(r * self._global_filter)))
            f_g = max(0, min(255, int(g * self._global_filter)))
            f_b = max(0, min(255, int(b * self._global_filter)))

            # Update the buffer WITHOUT triggering a hardware write
            hw_neopixel[index] = (f_r, f_g, f_b)

        # ONE hardware push per frame
        hw_neopixel.write()

    def _update_ring(self):
        hw = self._ring._neopixel
        for index in range(self._ring_count):
            rotated_index = int((index - self._ring_offset) % self._ring_count)
            r, g, b = self._ring_model[rotated_index].color
            # apply the filter (0.0 to 1.0)
#           f_r = int(r * self._global_filter)
#           f_g = int(g * self._global_filter)
#           f_b = int(b * self._global_filter)
            # use max/min to force the value into a safe 8-bit range
            f_r = max(0, min(255, int(r * self._global_filter)))
            f_g = max(0, min(255, int(g * self._global_filter)))
            f_b = max(0, min(255, int(b * self._global_filter)))
            # debug: Only print when a pixel is supposed to be black
#           if r == 0 and g == 0 and b == 0:
#               self._log.info('DEBUG: Pixel {} (rot {}) raw: (0,0,0) -> filtered: ({},{},{})'.format(
#                   index, rotated_index, f_r, f_g, f_b))
            self._ring.set_color(index, (f_r, f_g, f_b))
#           self._ring.set_color(index, self._ring_model[rotated_index].color)

    def _set_ring_color(self, index, color):
        self._log.info('set ring color at {} to {}'.format(index, color))
        actual_index = (index + self._ring_offset) % self._ring_count
        self._ring_model[actual_index].base_color = color
        self._ring_model[actual_index].color = color.rgb
        self._ring.set_color(index, color.rgb)

    def _restart_timer(self, freq=None):
        # restart timer 1 if either rotate or theme is enabled.
        if freq:
            self._ring_timer_hz = freq
        self._ring_timer.deinit()
        if self._enable_rotate or self._enable_theme:
            self._ring_timer.init(freq=self._ring_timer_hz, callback=self._action)

    def _action(self, t):
        if self._enable_rotate:
            self._rotate_pending = True
        if self._enable_theme:
            self._theme_pending = True

    def tick(self, delta_ms):
        # 1. manage brightness ramping state
        if self._btn_dimmer and self._btn_dimmer.is_down:
            if self._btn_dimmer.get_hold_duration() > 500:
                self._is_ramping = True
        else:
            self._is_ramping = False
        # 2. execute ramping
        if self._is_ramping:
            self._filter_phase += (delta_ms * 0.002)
            # Scales sine -1.0->1.0 to 0.1->1.0
            self._global_filter = 0.55 + 0.45 * math.sin(self._filter_phase)
            self._update_ring()
        # deferred button actions, set from IRQ handlers
        if self._mode_pending:
            self._mode_pending = False
            self._run_mode()
        if self._off_pending:
            self._off_pending = False
            self._run_off()
        if self._candle_active:
            self._candle_elapsed += delta_ms
            if self._candle_elapsed >= self._candle_interval_ms:
                self._candle_elapsed = 0
                self._candle_step()
        # 3. animation logic (Rotate/Theme)
        if self._rotate_pending:
            self._rotate_pending = False
            self._rotate_ring()
        if self._theme_pending:
            self._theme_pending = False
            self._theme()

        super().tick(delta_ms)

    def x_tick(self, delta_ms):
        # 1. Update Button States
        if self._btn_dimmer: self._btn_dimmer.check()
        # 2. Handle Brightness Ramping (while button is held)
        if self._is_ramping:
            # fluctuate phase: adjust 0.002 to change speed
            self._filter_phase += (delta_ms * 0.002) 
            # use sin wave to fluctuate between 0.1 and 1.0
            self._global_filter = 0.55 + 0.45 * math.sin(self._filter_phase)
            self._update_ring()
        # handle deferred ring updates first
        if self._rotate_pending:
            self._rotate_pending = False
            self._rotate_ring()
        if self._theme_pending:
            self._theme_pending = False
            self._theme()
        # then handle pixel off and parent tick
        super().tick(delta_ms)

    # theme processing ┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈

    def _populate(self, count, palette_name):
        palette = self._palettes.get(palette_name)
        if palette is None:
            self._log.error("no such palette: '{}'".format(palette_name))
            return
        for pixel in self._ring_model:
            pixel.reset()
            pixel.phase = random.random()
        selected = []
        available = list(range(self._ring_count))
        for _ in range(count):
            idx = random.randrange(len(available))
            selected.append(available.pop(idx))
        for i in selected:
            color = random.choice(palette)
            self._ring_model[i]. base_color = color
            self._ring_model[i].color = color.rgb
        self._update_ring()

    def _init_theme(self, reset=False):
        # disable heartbeat when theme starts
        self._enable_heartbeat(False)
        if reset:
            self.reset_ring()
            existing_count = 0
        else:
            existing_count = sum(1 for p in self._ring_model if p.is_active())
        new_pixels_needed = max(0, self._theme_target_pixels - existing_count)
        available_colors = [c for c in Color.all_colors() if c != COLOR_BLACK]
        if new_pixels_needed > 0:
            empty_positions = [i for i in range(self._ring_count) if not self._ring_model[i].is_active()]
            for _ in range(new_pixels_needed):
                if not empty_positions:
                    break
                idx = random.randrange(len(empty_positions))
                pos = empty_positions.pop(idx)
                color = random.choice(available_colors)
                self._ring_model[pos].base_color = color
                self._ring_model[pos].color = color.rgb
                self._ring_model[pos].phase = random.random()
        self._update_ring()

    def _theme(self):
        for index in range(self._ring_count):
            pixel = self._ring_model[index]
            if not pixel.is_active():
                continue
            pixel.phase = (pixel.phase + 1.0 / self._pulse_steps) % 1.0
            brightness = (math.sin(pixel.phase * 2 * math.pi) + 1) / 2
            r, g, b = pixel.base_color.rgb
            pixel.color = (int(r * brightness), int(g * brightness), int(b * brightness))
        self._update_ring()

    # ┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈

    def print_help(self):
        super().print_help()
        print('''    ring clear |                            # set all ring pixels off
       | all ( off | clear | <name> )       # set all ring pixels off or to color
    rotate on | off | fwd | cw | rev | ccw  # control ring pixel rotation
       | hz <n>                             # set rotation frequency
    theme on | off                          # enable/disable theme pulsation
       | hz <n>                             # set theme pulse frequency
       | pixels <count>                     # enable randomly-placed pixels in current palette
       | palette <name> <count>             # set palette with count of randomly-placed pixels
''')

    def pre_process(self, cmd, arg0, arg1, arg2, arg3, arg4):
        '''
        Pre-process the arguments, returning True and a color if a match occurs.
        Such a match precludes further processing.
        '''
#       self._log.info("ring: pre-process command '{}' with arg0: '{}'; arg1: '{}'; arg2: '{}'; arg3: '{}'; arg4: '{}'".format(cmd, arg0, arg1, arg2, arg3, arg4))
        if arg0 == "__extend_here__":
            return False, None

        elif arg0 == "ring":
            try:
                _rotating = self._enable_rotate
                if arg1 == 'clear':
                    self.reset_ring()
                    return True, COLOR_BLACK
                elif arg1 == 'all':
                    if arg2 == 'off' or arg2 == 'clear':
                        self.reset_ring()
                        return True, COLOR_DARK_GREEN
                    else:
                        color = self._get_color(arg2, arg3)
                        if not color:
                            self._log.error("could not find color: arg2: '{}'; arg3: '{}'".format(arg2, arg3))
                            return True, COLOR_RED
                        for idx in range(self._ring_count):
                            self._set_ring_color(idx, color)
                        return True, COLOR_DARK_GREEN
                else:
#                   self._log.info("ring command '{}' with arg0: '{}'; arg1: '{}'; arg2: '{}'; arg3: '{}'; arg4: '{}'".format(cmd, arg0, arg1, arg2, arg3, arg4))
                    index = int(arg1) - 1
                    if 0 <= index < self._ring_count:
                        color = self._get_color(arg2, arg3)
                        if color:
                            self._set_ring_color(index, color)
                            return True, COLOR_DARK_GREEN
                    else:
                        self._log.error("index value {} out of bounds (1-{}).".format(index, self._ring_count))
                        return True, COLOR_RED
                self._log.error("could not process input: '{}'".format(cmd))
            except Exception as e:
                self._log.error('{} raised by ring command: {}'.format(type(e), e))
                sys.print_exception(e)
                raise
            finally:
                self._enable_rotate = _rotating
            return True, COLOR_RED

        elif arg0 == "rotate":
            if arg1:
                if arg1 == 'on':
                    self._enable_rotate = True
                    self._restart_timer()
                    return True, COLOR_DARK_GREEN
                elif arg1 == 'off':
                    self._enable_rotate = False
                    self._restart_timer()
                    return True, COLOR_DARK_GREEN
                elif arg1 == 'fwd' or arg1 == 'cw':
                    self._rotate_direction = 1
                    return True, COLOR_DARK_GREEN
                elif arg1 == 'rev' or arg1 == 'ccw':
                    self._rotate_direction = -1
                    return True, COLOR_DARK_GREEN
                elif arg1 == 'hz':
                    hz = int(arg2)
                    if hz > 0:
                        self._restart_timer(hz)
                        return True, COLOR_DARK_GREEN
                    else:
                        return True, COLOR_RED
                else:
                    shift = int(arg1)
                    self._rotate_ring(shift)
                return True, COLOR_DARK_GREEN
            else:
                return True, COLOR_RED

        elif arg0 == "theme":
            try:
#               self._log.info("theme '{}' with arg0: '{}'; arg1: '{}'; arg2: '{}'; arg3: '{}'; arg4: '{}'".format(cmd, arg0, arg1, arg2, arg3, arg4))
                if arg1:
                    if arg1 == 'on':
                        self._init_theme()
                        self._enable_theme = True
                        return True, COLOR_DARK_GREEN
                    elif arg1 == 'off':
                        self._enable_theme = False
                        self._restart_timer()
                        return True, COLOR_DARK_GREEN
                    elif arg1 == 'hz':
                        hz = int(arg2)
                        if hz > 0:
                            self._restart_timer(hz)
                            return True, COLOR_DARK_GREEN
                        return True, COLOR_RED
                    elif arg1 == 'pixels':
                        _themed = self._enable_theme
                        try:
                            self._enable_theme = False
                            target = int(arg2)
                            if 1 <= target <= self._ring_count:
                                self._theme_target_pixels = target
                                self._init_theme(reset=True)
                                return True, COLOR_DARK_GREEN
                            return True, COLOR_RED
                        finally:
                            self._enable_theme = _themed

                    elif arg1 in self._palettes:
                        _themed = self._enable_theme
                        _rotating = self._enable_rotate
                        self._enable_rotate = False
                        self._enable_theme = False
                        self._ring_offset = 0
                        # <class 'TypeError'> raised with palette name: can't convert NoneType to int
                        try:
                            target = int(arg2)
                            self._theme_target_pixels = target
                            if 1 <= target <= self._ring_count:
                                self._populate(target, arg1)
                                return True, COLOR_DARK_GREEN
                            else:
                                return True, COLOR_RED
                        except Exception as e:
                            self._log.error('{} raised with palette name: {}'.format(type(e), e))
                            return True, COLOR_RED
                        finally:
                            self._enable_theme = _themed
                            self._enable_rotate = _rotating
                        return True, COLOR_DARK_GREEN

                    elif arg1 == 'steps':
                        steps = int(arg2)
                        if steps > 0:
                            self._pulse_steps = steps
                            return True, COLOR_DARK_GREEN
                        return True, COLOR_RED
                    else:
                        self._log.error("could not process input:  '{}'".format(cmd))
                        return True, COLOR_RED
                    return True, COLOR_DARK_GREEN
                else:
                    return True, COLOR_RED
            except Exception as e:
                self._log.error('{} raised by theme command: {}'.format(type(e), e))
                sys.print_exception(e)
                raise

        else:
            return super().pre_process(cmd, arg0, arg1, arg2, arg3, arg4)

    def post_process(self, cmd, arg0, arg1, arg2, arg3, arg4):
        '''
        Post-process the arguments, returning False and no color if no match on arg0 occurs.
        '''
#       self._log.info("post-process command '{}' with arg0: '{}'; arg1: '{}'; arg2: '{}'; arg3: '{}'; arg4: '{}'".format(cmd, arg0, arg1, arg2, arg3, arg4))
        if arg0 == "__extend_here__":
            return False, None
        else:
            return super().post_process(cmd, arg0, arg1, arg2, arg3, arg4)

#EOF
