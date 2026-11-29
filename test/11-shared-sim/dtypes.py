from radical.doppelganger.components import DataType, SharedSubtaskLabel

SENSOR_DTYPE = DataType("sensor")
INFERENCE_DTYPE = DataType("inference-from-mymodel")

ZMQ_PS_BROKER_PUB = "tcp://127.0.0.1:5000"
ZMQ_PS_BROKER_SUB = "tcp://127.0.0.1:5001"


# For MyAgent, share the SHARED_SIM
SHARED_SIM = SharedSubtaskLabel("shared sim")

# The sensors run as function tasks, outside the twin's process: they
# publish to these channels, which run_me.py binds to the dtypes.
SENSOR_CHANNEL = "demo11/sensor"
