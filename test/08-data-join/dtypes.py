from radical.doppelganger.components import DataType, JoinDataType

NUMBER_SENSOR_DTYPE = DataType("number")
LETTER_SENSOR_DTYPE = DataType("letter")

INFERENCE_DTYPE = DataType("inference")

ZMQ_PS_BROKER_PUB = "tcp://127.0.0.1:5000"
ZMQ_PS_BROKER_SUB = "tcp://127.0.0.1:5001"

# The sensors run as function tasks, outside the twin's process: they
# publish to these channels, which run_me.py binds to the dtypes.
NUMBER_CHANNEL = "demo08/numbers"
LETTER_CHANNEL = "demo08/letters"
