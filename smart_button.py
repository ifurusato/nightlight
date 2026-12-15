
from machine import Pin
import time

class SmartButton:
    def __init__(self, gpio, callback, debounce_ms=50, double_click_ms=300):
        self.gpio = gpio
        self.callback = callback
        self.debounce_ms = debounce_ms
        self.double_click_ms = double_click_ms

        self.pin = Pin(gpio, Pin.IN, Pin.PULL_UP)
        self._last_state = self.pin.value()
        self._last_time = time.ticks_ms()
        self._last_up_time = 0

        self.is_down = False
        self.press_start_ms = 0

        self.pin.irq(
            trigger=Pin.IRQ_FALLING | Pin.IRQ_RISING,
            handler=self._handler
        )

    def _handler(self, pin):
        now = time.ticks_ms()
        state = pin.value()

        if state != self._last_state and time.ticks_diff(now, self._last_time) > self.debounce_ms:
            self._last_state = state
            self._last_time = now

            if state == 0:  # Down
                self.is_down = True
                self.press_start_ms = now
                self.callback(self.gpio, 'down')
            else:  # Up
                self.is_down = False
                self.callback(self.gpio, 'up')

                if time.ticks_diff(now, self._last_up_time) < self.double_click_ms:
                    self.callback(self.gpio, 'double')
                    self._last_up_time = 0
                else:
                    self._last_up_time = now

    def get_hold_duration(self):
        if not self.is_down:
            return 0
        return time.ticks_diff(time.ticks_ms(), self.press_start_ms)

#EOF
