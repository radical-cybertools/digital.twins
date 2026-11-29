"""The dtypes this demo's twins are wired with.

Shipped to the service by value along with the components -- the service
has no copy of this directory.
"""

from digitaltwin.components import DataType

SENSOR_DTYPE = DataType("sensor")
INFERENCE_DTYPE = DataType("inference")

# What EchoSink republishes the answers under, for the dashboard and any
# client.  A dtype of its own: republishing on INFERENCE_DTYPE, which the
# sink consumes, would feed its own messages back to it.
RESULT_DTYPE = DataType("result")
