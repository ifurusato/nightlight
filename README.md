# Nightlight

> ![Nightlight](img/nightlight.jpg)
>
> *Figure 1: An ESP32-based NeoPixel Nightlight.*

A MicroPython nightlight for a UM TinyS3 (ESP32-S3) driving an 8-pixel NeoPixel ring.

This uses two hardware pushbuttons to control the nightlight's mode and brightness.


## Hardware

- Unexpected Maker TinyS3 microcontroller (but any microcontroller would likely work just fine)
- 8-pixel NeoPixel ring on GPIO 44
- Onboard NeoPixel on GPIO 18 (status indicator)
- Left button on GPIO 5: advances to the next mode
- Right button on GPIO 4: hold to dim, double-click to turn the ring off
- 5V USB-style wall wart for a power supply


## Modes

Each left-button press advances through the modes in `ringcontroller.py`:

0. Candlelight (animation)
1. Static embers
2. Static embers
3. Dynamic candlelight
4. Static embers and tangerine
5. Static dark oranges
6. Dynamic embers
7. Dynamic warm

Mode 0 uses a configured animation function.

Modes 1 through 7 are defined as "themes": a set of actions passed to the ring controller,
where changes occur per tick. These can be easily modified to suit your fancy.

Modes 8 to 10 are defined but not currently selectable.


## Customised Modes

You can also modify the existing modes or add your own. They're defined by the set of 
available commands in `ringcontroller.py', where commands are short strings that turn
themes and rotation on or off, or set pixel colors. E.g.,

```
        self._modes.append([ # mode 4: static embers/tangerine .................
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
```

The available colors are defined in `colors.py` such as `COLOR_EMBERS` or `COLOR_TANGERINE`,
and then referred to in the configuration by a lowercased version of that defined color name
minus the `COLOR_` prefix. You can find the complete list of commands defined in the class.


## Files

- `main.py`: entry point, configures the board and runs the controller loop
- `controller.py`: base command processor, including the onboard NeoPixel and heartbeat
- `ringcontroller.py`: ring modes, animations, and button handling
- `ctrl.py`: serial REPL for sending commands to the controller
- `colors.py`: named colours
- `pixel.py`, `neopixel.py`: NeoPixel wrapper and driver
- `smart_button.py`, `simple_button.py`: button handling


## Requirements

This code was developed with MicroPython version 1.27.0, but doesn't use any syntax features
found in the most recent distributions, so it likely will work on older versions. This should
also work on any MicroPython board with suitable code changes.


## Status

This project is functional as posted, with few if any future changes expected.


## Support & Liability

This project comes with no promise of support or acceptance of liability. Use at your own risk.


## Copyright & License

All contents (including software, documentation and images) Copyright 2026 Ichiro Furusato.
All rights reserved.

Software and documentation are distributed under the MIT License, see the LICENSE file included 
with the project.

