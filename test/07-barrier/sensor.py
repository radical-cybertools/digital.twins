import asyncio
import os
import sys
import time

from radical.asyncflow import WorkflowEngine
from radical.doppelganger.components import DataType, UtilityTask

import random

import logging

from radical.doppelganger.streaming import PubSubClient

logger = logging.getLogger(__name__)


class MySensor(UtilityTask):
    def __init__(self, flow: WorkflowEngine, delay, output_dt: DataType):
        super().__init__(flow)
        self.flow = flow
        self.delay = delay
        self.output_dt = output_dt

    async def main_loop(self, runtime, in_data):
        # the twin's own client: what is published here reaches the graph
        ps = runtime.stream
        for i in range(60):
            print(f"Publish {self.output_dt}. Val: {i}")
            await ps.publish(self.output_dt, i)
            await asyncio.sleep(self.delay)
