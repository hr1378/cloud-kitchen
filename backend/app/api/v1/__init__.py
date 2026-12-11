from flask import Blueprint

from . import admin, auth, kitchens, menus, orders, realtime

api_v1_bp = Blueprint("api_v1", __name__)
api_v1_bp.register_blueprint(auth.bp)
api_v1_bp.register_blueprint(admin.bp)
api_v1_bp.register_blueprint(kitchens.bp)
api_v1_bp.register_blueprint(menus.bp)
api_v1_bp.register_blueprint(orders.bp)
api_v1_bp.register_blueprint(realtime.bp)
