from radical.doppelganger.components import DataType

SENSOR_DTYPE = DataType("sensor")
INFERENCE_DTYPE = DataType("inference-from-mymodel")

# The sensors run as function tasks, outside the twin's process: they
# publish to these channels, which run_me.py binds to the dtypes.
SENSOR_CHANNEL = "demo03/sensor"
