from __future__ import annotations

from flask import Blueprint, jsonify, request

from admin import service as admin_service
from admin.service import AdminServiceError
from auth import repository as auth_repository
from common.auth_context import get_current_user, require_auth, require_capability


def create_admin_blueprint(**deps):
    bp = Blueprint('admin', __name__)

    def _audit(event_type: str, actor, **details):
        auth_repository.log_audit_event(
            event_type,
            user_email=details.pop("target_email", None),
            actor_email=actor.email if actor else None,
            details=details,
            ip_address=request.remote_addr,
        )

    @bp.route('/api/users', methods=['GET'])
    @require_capability("admin_users")
    def get_users():
        return jsonify({'users': admin_service.list_users()}), 200

    @bp.route('/api/users/approve', methods=['PUT'])
    @require_capability("admin_users")
    def approve_user():
        data = request.get_json() or {}
        user_id = data.get('user_id')
        role = data.get('role')
        if not user_id or not role or role not in ('User', 'Admin'):
            return jsonify({'error': 'Valid user_id and role (User/Admin) required'}), 400
        try:
            admin_service.approve_user(user_id, role)
            _audit("user_approved", get_current_user(), user_id=user_id, role=role)
            return jsonify({'message': f'User approved with role: {role}'}), 200
        except AdminServiceError as exc:
            return jsonify({'error': str(exc)}), 404

    @bp.route('/api/users/reject', methods=['PUT'])
    @require_capability("admin_users")
    def reject_user():
        data = request.get_json() or {}
        user_id = data.get('user_id')
        if not user_id:
            return jsonify({'error': 'user_id required'}), 400
        try:
            admin_service.reject_user(user_id)
            _audit("user_rejected", get_current_user(), user_id=user_id)
            return jsonify({'message': 'User rejected successfully'}), 200
        except AdminServiceError as exc:
            return jsonify({'error': str(exc)}), 404

    @bp.route('/api/users', methods=['POST'])
    @require_capability("admin_users")
    def create_user():
        data = request.get_json() or {}
        try:
            user = admin_service.create_user(
                username=data.get('username', '').strip(),
                email=data.get('email', '').strip().lower(),
                password=data.get('password', ''),
                role=data.get('role', 'User'),
                status=data.get('status', 'Pending'),
            )
            _audit("user_created", get_current_user(), target_email=user["email"])
            return jsonify({'message': 'User created successfully', 'user': user}), 201
        except AdminServiceError as exc:
            code = 409 if "already exists" in str(exc) else 400
            return jsonify({'error': str(exc)}), code

    @bp.route('/api/users/<int:user_id>', methods=['PUT'])
    @require_capability("admin_users")
    def update_user(user_id):
        data = request.get_json() or {}
        try:
            admin_service.update_user(
                user_id,
                username=data.get('username', '').strip(),
                email=data.get('email', '').strip().lower(),
                role=data.get('role'),
                status=data.get('status'),
            )
            _audit("user_updated", get_current_user(), user_id=user_id)
            return jsonify({'message': 'User updated successfully'}), 200
        except AdminServiceError as exc:
            code = 409 if "already exists" in str(exc) else 404 if "not found" in str(exc) else 400
            return jsonify({'error': str(exc)}), code

    @bp.route('/api/users/<int:user_id>', methods=['DELETE'])
    @require_capability("admin_users")
    def delete_user(user_id):
        try:
            username = admin_service.delete_user(user_id)
            _audit("user_deleted", get_current_user(), user_id=user_id, username=username)
            return jsonify({'message': f'User {username} deleted successfully'}), 200
        except AdminServiceError as exc:
            return jsonify({'error': str(exc)}), 404

    @bp.route('/api/functions', methods=['GET'])
    @require_auth
    def get_functions():
        return jsonify({'functions': admin_service.list_functions()}), 200

    @bp.route('/api/assign-function', methods=['POST'])
    @require_capability("admin_permissions")
    def assign_function():
        data = request.get_json() or {}
        function_name = data.get('function_name')
        user_email = data.get('user_email')
        if not function_name or not user_email:
            return jsonify({'error': 'function_name and user_email required'}), 400
        try:
            actor = get_current_user()
            admin_service.assign_function(function_name, user_email, actor.email)
            _audit("function_assigned", actor, target_email=user_email, function=function_name)
            return jsonify({'message': f'User {user_email} assigned to {function_name}'}), 201
        except AdminServiceError as exc:
            code = 409 if "already assigned" in str(exc) else 400
            return jsonify({'error': str(exc)}), code

    @bp.route('/api/function-assignments/<function_name>', methods=['GET'])
    @require_auth
    def get_function_assignments(function_name):
        return jsonify({'assignments': admin_service.get_function_assignments(function_name)}), 200

    @bp.route('/api/user-authorization/<function_name>', methods=['GET'])
    @require_auth
    def check_user_authorization(function_name):
        current_user = get_current_user()
        if current_user.status != 'Approved':
            return jsonify({'authorized': False, 'error': 'User not approved'}), 403
        if current_user.role == 'Admin':
            return jsonify({'authorized': True}), 200
        return jsonify({'authorized': function_name in current_user.permissions.capabilities}), 200

    @bp.route('/api/function-assignments/<int:assignment_id>', methods=['DELETE'])
    @require_capability("admin_permissions")
    def remove_function_assignment(assignment_id):
        try:
            admin_service.remove_function_assignment(assignment_id)
            _audit("function_unassigned", get_current_user(), assignment_id=assignment_id)
            return jsonify({'message': 'Assignment removed successfully'}), 200
        except AdminServiceError as exc:
            return jsonify({'error': str(exc)}), 404

    @bp.route('/api/admin/ownership/unassigned', methods=['GET'])
    @require_capability("admin_permissions")
    def get_unassigned_workspace_assets():
        try:
            return jsonify(admin_service.list_unassigned_workspace_assets()), 200
        except AdminServiceError as exc:
            return jsonify({'error': str(exc)}), 400

    @bp.route('/api/admin/ownership/assign', methods=['POST'])
    @require_capability("admin_permissions")
    def assign_workspace_ownership():
        data = request.get_json() or {}
        try:
            actor = get_current_user()
            result = admin_service.assign_workspace_ownership(
                asset_type=data.get('asset_type', ''),
                asset_ids=data.get('asset_ids', []),
                user_email=data.get('user_email', ''),
            )
            _audit(
                "workspace_ownership_assigned",
                actor,
                target_email=result["assigned_to"],
                asset_type=result["asset_type"],
                selected_count=result["selected_count"],
                projects_assigned=result["projects_assigned"],
                modules_assigned=result["modules_assigned"],
                testcases_assigned=result["testcases_assigned"],
                test_suites_assigned=result["test_suites_assigned"],
            )
            return jsonify(result), 200
        except AdminServiceError as exc:
            return jsonify({'error': str(exc)}), 400

    return bp
