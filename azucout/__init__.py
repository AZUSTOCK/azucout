"""azucout — Zero-dependency structured console output, progress & timer library."""
from .cout import Cout, CoutHandler, cout, prange, styled
from .progress import ProgressBar, Spinner

__version__ = "0.0.1"
__all__ = ["Cout", "CoutHandler", "cout", "styled", "ProgressBar", "Spinner", "prange", "__version__"]
