"""Credit wallet, price catalog and image billing services."""
from .pricing import PricingMixin
from .wallet import WalletMixin
from .images import ImageBillingMixin


class BillingMixin(PricingMixin,WalletMixin,ImageBillingMixin):
    pass
