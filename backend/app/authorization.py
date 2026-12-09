"""Explicit method/path policies: new endpoints receive no implicit rights."""
import re

INVENTORY_READ = "inventory:read"
STATISTICS_READ = "statistics:read"
EXPIRY_READ = "expiry:read"
NOTIFICATIONS_READ = 'notifications:read'
NOTIFICATIONS_ACK = 'notifications:ack'
SCOPES = {INVENTORY_READ, STATISTICS_READ, EXPIRY_READ, NOTIFICATIONS_READ, NOTIFICATIONS_ACK}

ID = r"[1-9][0-9]*"
# Scope rights are independent. None includes media, CSV, settings, barcode
# lookups, inventory writes, identities, docs or backup. Acknowledgement has its
# own independent scope and never grants inventory mutation rights.
TOKEN_ROUTES = [
    (r'/api/(?:notification-events|notification-summary)', NOTIFICATIONS_READ),
    (r"/api/(?:products|stock|categories|locations)", INVENTORY_READ),
    (rf"/api/products/{ID}", INVENTORY_READ),
    (r"/api/stats", STATISTICS_READ),
    (r"/api/expiry", EXPIRY_READ),
]
SESSION_ROUTES = [
    (r'/api/ocr/expiry-label', {'POST'}, 'member'),
    (rf'/api/stock/{ID}/ocr', {'POST'}, 'member'),
    (rf'/api/stock/{ID}/photos/[a-f0-9]{{32}}/ocr', {'POST'}, 'member'),
    (rf'/api/stock/{ID}/expiry-confirmation', {'PATCH'}, 'member'),
    (r'/api/barcode/interpret', {'POST'}, 'member'),
    (r'/api/auth/notification-preferences', {'GET','PATCH'}, 'member'),
    (r'/api/(?:notification-events|notification-summary)', {'GET'}, 'member'),
    (r'/api/notification-events/[a-f0-9]{32}/ack', {'POST'}, 'member'),
    (rf'/api/stock/{ID}/photos', {'GET', 'POST'}, 'member'),
    (rf'/api/stock/{ID}/photos/from-legacy', {'POST'}, 'member'),
    (rf'/api/stock/{ID}/photos/[a-f0-9]{{32}}', {'DELETE'}, 'member'),
    (r'/api/batch-photos/[a-f0-9]{32}/(?:image|thumbnail)', {'GET'}, 'member'),
    (r'/api/legacy-product-images', {'GET'}, 'member'),
    (r'/api/legacy-product-images/[A-Za-z0-9-]{1,64}/image', {'GET'}, 'member'),
    (r"/api/activity(?:/actors|/products)?", {"GET"}, "member"),
    (r"/api/auth/preferences", {"GET", "PATCH", "DELETE"}, "member"),
    (r"/api/auth/(?:session|users|tokens)", {"GET"}, "member"),
    (r"/api/auth/(?:activity|logout|logout-all|password|users|tokens)", {"POST"}, "member"),
    (rf"/api/auth/users/{ID}", {"PATCH", "DELETE"}, "admin"),
    (rf"/api/auth/tokens/{ID}", {"DELETE"}, "admin"),
    (r"/api/(?:products|locations|categories|shopping-list|stock)", {"GET", "POST"}, "member"),
    (rf"/api/(?:products|locations|categories|shopping-list|stock)/{ID}", {"PATCH", "DELETE"}, "member"),
    (rf"/api/products/{ID}", {"GET"}, "member"),
    (rf"/api/products/{ID}/(?:barcodes|refresh-from-off|merge)", {"POST"}, "member"),
    (rf"/api/products/{ID}/barcodes/[^/]+", {"DELETE"}, "member"),
    (r"/api/barcode/[^/]+", {"GET"}, "member"),
    (r"/api/(?:stats|expiry|consumption-log|consumption-log/export.csv|stock/export.csv)", {"GET"}, "member"),
    (r"/api/settings", {"GET", "PATCH"}, "member"),
    (r"/api/stock/import.csv", {"POST"}, "member"),
    (r"/api/stock/bulk/(?:consume|delete|move)", {"POST"}, "member"),
    (rf"/api/stock/(?:{ID}/consume|undo/{ID})", {"POST"}, "member"),
    (r"/api/shopping-list/done", {"DELETE"}, "member"),
    (r"/api/shopping-list/add-low-stock", {"POST"}, "member"),
    (r"/(?:docs|redoc|openapi.json|docs/oauth2-redirect)", {"GET"}, "admin"),
    (r"/uploads/[^/]+", {"GET", "HEAD"}, "member"),
]


def policy(path, method):
    if path == "/api/health" and method == "GET" or path == "/api/auth/login" and method == "POST":
        return "public"
    for pattern, methods, role in SESSION_ROUTES:
        if method in methods and re.fullmatch(pattern, path):
            if path in {"/api/auth/users", "/api/auth/tokens"}:
                return "admin"
            return role
    return None


def token_scope(path, method):
    if method == 'POST' and re.fullmatch(r'/api/notification-events/[a-f0-9]{32}/ack', path):
        return NOTIFICATIONS_ACK
    if method != "GET":
        return None
    for pattern, scope in TOKEN_ROUTES:
        if re.fullmatch(pattern, path):
            return scope
    return None
