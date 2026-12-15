
from machine import Pin
import time

DEBOUNCE_MS = 50

last_time = {
    4: 0,
    5: 0
}

last_state = {
    4: 1,
    5: 1
}

def make_handler(gpio):
    def handler(pin):
        global last_time, last_state

        now = time.ticks_ms()

        if time.ticks_diff(now, last_time[gpio]) < DEBOUNCE_MS:
            return

        last_time[gpio] = now

        state = pin.value()

        if state == last_state[gpio]:
            return

        last_state[gpio] = state

        if state == 0:
            print(f"Button GPIO{gpio} DOWN")
        else:
            print(f"Button GPIO{gpio} UP")

    return handler


btn4 = Pin(4, Pin.IN, Pin.PULL_UP)
btn5 = Pin(5, Pin.IN, Pin.PULL_UP)

btn4.irq(trigger=Pin.IRQ_FALLING | Pin.IRQ_RISING,
          handler=make_handler(4))

btn5.irq(trigger=Pin.IRQ_FALLING | Pin.IRQ_RISING,
          handler=make_handler(5))

print("Button handlers active")
