import asyncio
import os
import sys
import time

from radical.asyncflow import WorkflowEngine
from radical.doppelganger.runtime import RuntimeAPI
from radical.doppelganger.streaming import CODEC_CLOUDPICKLE, ChannelPublisher, ZMQ_PS_Client, PubSubClient
from radical.doppelganger.components import UtilityTask
from dtypes import *
import random

import logging

logger = logging.getLogger(__name__)


class NumberSensor(UtilityTask):
    def __init__(self, flow: WorkflowEngine):
        super().__init__(flow)
        self.flow = flow

        @self.flow.function_task
        async def task(cfg):
            pclient = await ChannelPublisher.open(NUMBER_CHANNEL, CODEC_CLOUDPICKLE, config=cfg)
            try:

                for i in range(35):
                    await pclient.publish(i)
                    await asyncio.sleep(1)
            finally:
                await pclient.close()

        self.task = task

    async def main_loop(self, runtime: RuntimeAPI, in_data):
        await self.task(runtime.stream_config)


class LetterSensor(UtilityTask):
    def __init__(self, flow: WorkflowEngine):
        super().__init__(flow)
        self.flow = flow

        @self.flow.function_task
        async def task(cfg):
            pclient = await ChannelPublisher.open(LETTER_CHANNEL, CODEC_CLOUDPICKLE, config=cfg)
            try:

                alphabet = "abcdefghijklmnopqrstuvwxyz"
                for i in range(26):
                    await pclient.publish(alphabet[i])
                    await asyncio.sleep(1)
            finally:
                await pclient.close()

        self.task = task

    async def main_loop(self, runtime: RuntimeAPI, in_data):
        await self.task(runtime.stream_config)
