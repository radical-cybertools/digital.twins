import asyncio
import os
import sys

from radical.asyncflow import WorkflowEngine
from radical.doppelganger.components import UtilityTask
from radical.doppelganger.runtime import RuntimeAPI
from radical.doppelganger.streaming import CODEC_CLOUDPICKLE, ChannelPublisher, PubSubClient, PubSubConfig
from dtypes import *
import random

import logging

logger = logging.getLogger(__name__)


class MySensor(UtilityTask):
    def __init__(self, flow: WorkflowEngine):
        super().__init__(flow)
        self.flow = flow

        @self.flow.function_task
        async def test(ps_config: PubSubConfig):
            ps = await ChannelPublisher.open(SENSOR_CHANNEL, CODEC_CLOUDPICKLE, config=ps_config)
            try:
                for i in range(30):
                    val = random.random()
                    print(f"Sensor val: {val} - {i}")
                    await ps.publish(val)
                    await asyncio.sleep(1)
            finally:
                await ps.close()

        self.task = test

    async def main_loop(self, runtime: RuntimeAPI, in_data):
        await self.task(runtime.stream_config)
