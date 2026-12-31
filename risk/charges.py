"""Indian cash delivery. Rates in bps except for flat charges in INR."""
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Delivery:
    slippage: float = 5
    brokerage: float = 0
    dp: float = 15.34  # GST inclusive, one debit per stock/day
    multiple: float = 1

    def __post_init__(self):
        if not all(isfinite(x) and x >= 0 for x in vars(self).values()) or self.multiple < 1:
            raise ValueError('Invalid delivery costs.')
        if max(self.brokerage, self.slippage) * self.multiple > 1000:
            raise ValueError('Check the units. Enter basis points.')

    def bill(self, gross, sell=False):
        """One consolidated order. Model adverse impact before charging statutory levies."""
        if not isfinite(gross) or gross <= 0:
            raise ValueError('Order value must be positive.')
        slip = gross * self.slippage * self.multiple / 10000
        value = (gross - slip if sell else gross + slip) * self.multiple
        broker = value * self.brokerage / 10000
        nse = value * .0000307
        sebi = value * 10 / 1e7
        ipft = value * .01 / 1e7
        return dict(impact=slip, brokerage=broker, stt=value * .001, nse=nse, sebi=sebi,
                    ipft=ipft, gst=.18 * (broker + nse + sebi + ipft),
                    stamp=0 if sell else value * .00015, dp=self.dp * self.multiple if sell else 0)

    def cost(self, gross, sell=False):
        return sum(self.bill(gross, sell).values())
