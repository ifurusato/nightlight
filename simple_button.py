
from machine import Pin
import time

class SimpleButton:

    def __init__(self, gpio, callback, debounce_ms=50):
        self.gpio = gpio
        self.callback = callback
        self.debounce_ms = debounce_ms
        self.pin = Pin(gpio, Pin.IN, Pin.PULL_UP)
        self._last_state = self.pin.value()
        self._last_time = time.ticks_ms()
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
            self.callback(self.gpio, state)

#EOF
