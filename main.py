#!/micropython
# -*- coding: utf-8 -*-
#
# Copyright 2020-2026 by Ichiro Furusato. All rights reserved. This file is part
# of the Robot Operating System project, released under the MIT License. Please
# see the LICENSE file included as part of this package.
#
# author:   Ichiro Furusato
# created:  2025-11-16
# modified: 2026-02-11

import sys
import time
import asyncio

# configuration ┈┈┈┈┈┈┈┈┈┈┈┈┈┈

RELOAD_MODULES = True
BOARD = 'TINYS3'  # 'TINYS3' | 'TINYFX' | 'RPI_PICO' | 'STM32F405' | 'ESP32_TINY'

BOARD_CONFIGS = {
    'TINYS3': {
        'name': 'UM TinyS3',
        'controller_class': 'RingController',
        'family': 'TINYS3', # or more generally, ESP32
        'pixel_pin': None,  # set by tinys3.RGB_DATA
        'ring_pin': 44,
        'ring_count': 8,
        'color_order': 'GRB',
    }
}

config = BOARD_CONFIGS[BOARD]
print('configuring for {}…'.format(config['name']))

# ┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈

if RELOAD_MODULES:
    import gc
    for mod in ['main', 'i2c_slave', 'controller']:
        if mod in sys.modules:
            del sys.modules[mod]
    gc.collect()

def create_controller(config):
    """
    Dynamically import and instantiate the controller class based on config.
    """
    class_name = config['controller_class']
    module_name = class_name.lower()
    module = __import__(module_name)
    cls = getattr(module, class_name)
    return cls(config)

async def i2c_loop(controller):
    global enabled
    _last_time = time.ticks_ms()
    while enabled:
        _current_time = time.ticks_ms()
        controller.tick(time.ticks_diff(_current_time, _last_time))
        _last_time = _current_time
        await asyncio.sleep_ms(1)

def start():
    global enabled
    enabled = True
    try:
        controller = create_controller(config)
        asyncio.run(i2c_loop(controller))
    except KeyboardInterrupt:
        print('\nCtrl-C caught; exiting…')
    except Exception as e:
        print('ERROR: {} raised in start: {}'.format(type(e), e))
        sys.print_exception(e)
    finally:
        enabled = False
        print('complete.')

start()

#EOF
