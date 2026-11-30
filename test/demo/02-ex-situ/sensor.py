import asyncio
import datetime
import os
import sys
import time

from radical.asyncflow import WorkflowEngine
from radical.doppelganger.components import UtilityTask
from radical.doppelganger.streaming import PubSubClient
from dtypes import *
import random


import logging

logger = logging.getLogger(__name__)


class MySensor(UtilityTask):
    def __init__(self, flow: WorkflowEngine):
        super().__init__(flow)
        self.flow = flow

    async def main_loop(self, runtime, in_data):

        f = open("sensor.out", "w")
        f.write("SENSOR MEASUREMENTS ========================= \n")

        # the twin's own client: what is published here reaches the graph

        ps = runtime.stream

        for i in range(30):
            f.write(f"[{datetime.datetime.now()}] Publish: {i} \n")
            await ps.publish(SENSOR_DTYPE, i)
            f.flush()
            await asyncio.sleep(2)

        f.close()
