import asyncio
import os
import sys

from radical.asyncflow import WorkflowEngine
from radical.doppelganger.streaming import CODEC_CLOUDPICKLE, ChannelPublisher, ZMQ_PS_Client, PubSubClient
from radical.doppelganger.components import UtilityTask
from dtypes import *
import random

import logging

logger = logging.getLogger(__name__)


class MySensor(UtilityTask):
    def __init__(self, flow: WorkflowEngine):
        super().__init__(flow)
        self.flow = flow

        @self.flow.function_task
        async def task(cfg):
            pclient = await ChannelPublisher.open(SENSOR_CHANNEL, CODEC_CLOUDPICKLE, config=cfg)
            try:

                for i in range(30):
                    await asyncio.sleep(1)
                    print(f"Sensor val: {i}")
                    await pclient.publish(i)
            finally:
                await pclient.close()

        self.task = task

    async def main_loop(self, runtime, in_data):
        await self.task(runtime.stream_config)
