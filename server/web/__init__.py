"""Web layer: HTTP routes, Jinja pages and the JSON API.

It calls only the service layer (through `current_app.extensions["flute"]`) and never imports
the data layer. tests/test_layers.py checks this.
"""
from . import api, auth, pages, security


def register(app, services):
    app.extensions["flute"] = services
    security.init(app)
    app.register_blueprint(auth.bp)
    app.register_blueprint(api.bp)
    app.register_blueprint(pages.bp)
