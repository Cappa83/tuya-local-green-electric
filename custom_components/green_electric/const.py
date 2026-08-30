DOMAIN = "green_electric"
DATA_STORE = "store"
DATA_DISCOVERY = "discovery"

CONF_DEVICE_ID = "device_id"
CONF_LOCAL_KEY = "local_key"
CONF_TYPE = "type"
CONF_MANUFACTURER = "manufacturer"
CONF_MODEL = "model"
CONF_POLL_ONLY = "poll_only"
CONF_DEVICE_CID = "device_cid"
CONF_PROTOCOL_VERSION = "protocol_version"
API_PROTOCOL_VERSIONS = [3.3, 3.1, 3.2, 3.4, 3.5, 3.22, 3.42, 3.52]

CONF_EMAIL = "email"
CONF_COUNTRY_CODE = "country_code"
CONF_OTP = "otp"

# Green Electric onboarding is disabled until an approved provisioner endpoint
# is available. OEM signing material must never be shipped with the integration.
GREEN_ELECTRIC_PROVISIONER_URL = ""

GREEN_ELECTRIC_PRODUCT_ID = "hw50w7qvxluhslkk"
SUPPORTED_PRODUCT_IDS = frozenset({GREEN_ELECTRIC_PRODUCT_ID})
