import asyncio
import os
import sys

from radical.asyncflow import WorkflowEngine
from radical.doppelganger.components import UtilityTask
from radical.doppelganger.runtime import RuntimeAPI
from radical.doppelganger.streaming import PubSubClient, PubSubConfig
from dtypes import *
import random

import logging

logger = logging.getLogger(__name__)


class Timer(UtilityTask):
    def __init__(self, flow: WorkflowEngine):
        super().__init__(flow)
        self.flow = flow

    async def main_loop(self, runtime: RuntimeAPI, in_data):
        counter = 0
        # the twin's own client: what is published here reaches the graph
        ps = runtime.stream
        while True:
            await ps.publish(TIMER_TRIGGER_DTYPE, counter)
            await asyncio.sleep(1)
