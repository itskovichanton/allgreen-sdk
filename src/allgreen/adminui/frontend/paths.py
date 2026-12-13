"""Admin HTTP API paths. No Flet imports: loaded at process start from infra_middleware."""

PATH_LOGIN = "/webui/login"
PATH_PRODUCT_LOGO = "/webui/product-logo"
PATH_PRODUCT_JS = "/webui/product.js"
PATH_FILE_DOWNLOAD = "/webui/files"

__all__ = ["PATH_LOGIN", "PATH_PRODUCT_LOGO", "PATH_PRODUCT_JS", "PATH_FILE_DOWNLOAD"]
