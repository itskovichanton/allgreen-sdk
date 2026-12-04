"""Admin HTTP API paths."""

from src.allgreen.adminui.components.downloads import PATH_FILE_DOWNLOAD

PATH_LOGIN = "/webui/login"
PATH_PRODUCT_LOGO = "/webui/product-logo"
PATH_PRODUCT_JS = "/webui/product.js"

__all__ = ["PATH_LOGIN", "PATH_PRODUCT_LOGO", "PATH_PRODUCT_JS", "PATH_FILE_DOWNLOAD"]

