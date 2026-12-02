"""Release drill gate for the fictional guarded-relay publication scenario.

The package reuses the read-only ``changebook`` catalog/preview machinery and
adds the governance layer described in the drill brief:

* column projection for the candidate "new guard" (``guard``),
* an independent baseline isolation observer that reads artifacts on disk
  (``observer``),
* a first-launch gate that refuses any evidence whose source is not
  independent of the activity it would launch (``gate``),
* an end-to-end runner that executes the four drill cases and writes real
  records under ``release/runs`` (``runner``).

Standard library only.
"""

__version__ = "1.0.0"
