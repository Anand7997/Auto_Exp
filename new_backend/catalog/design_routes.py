from __future__ import annotations

from flask import jsonify, request

from catalog import design_service


def register_reusable_design_routes(bp, *, get_db_connection, current_actor, is_admin):
    def _actor_scope():
        actor = current_actor()
        return actor, is_admin(actor)

    def _handle_error(error: Exception):
        status_code = 400 if isinstance(error, ValueError) else 500
        return jsonify({"error": str(error)}), status_code

    @bp.route("/api/reusable-design/object-repository", methods=["GET"])
    def get_object_repository():
        conn = None
        try:
            actor, admin = _actor_scope()
            conn = get_db_connection()
            objects = design_service.list_governed_objects(
                conn,
                actor_email=actor.email,
                is_admin=admin,
                page_name=request.args.get("page_name"),
                search=request.args.get("search"),
            )
            return jsonify({"objects": objects, "count": len(objects)})
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    @bp.route("/api/reusable-design/business-modules", methods=["GET"])
    def get_reusable_business_modules():
        conn = None
        try:
            actor, admin = _actor_scope()
            conn = get_db_connection()
            project_id = request.args.get("project_id", type=int)
            include_steps = str(request.args.get("include_steps", "")).strip().lower() in {"1", "true", "yes"}
            modules = design_service.list_business_modules(
                conn,
                actor_email=actor.email,
                is_admin=admin,
                project_id=project_id,
                include_steps=include_steps,
            )
            return jsonify({"business_modules": modules, "count": len(modules)})
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    @bp.route("/api/reusable-design/business-modules", methods=["POST"])
    def create_reusable_business_module():
        conn = None
        try:
            actor, admin = _actor_scope()
            payload = request.get_json(silent=True) or {}
            conn = get_db_connection()
            module = design_service.create_or_update_business_module(
                conn,
                actor_email=actor.email,
                is_admin=admin,
                business_module_id=None,
                project_id=payload.get("project_id"),
                name=payload.get("module_name") or payload.get("name"),
                description=payload.get("description"),
                steps=payload.get("steps") or [],
                status=payload.get("status") or "draft",
                default_dataset_id=payload.get("default_dataset_id"),
            )
            return jsonify(module), 201
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    @bp.route("/api/reusable-design/business-modules/<int:business_module_id>", methods=["PUT"])
    def update_reusable_business_module(business_module_id: int):
        conn = None
        try:
            actor, admin = _actor_scope()
            payload = request.get_json(silent=True) or {}
            conn = get_db_connection()
            module = design_service.create_or_update_business_module(
                conn,
                actor_email=actor.email,
                is_admin=admin,
                business_module_id=business_module_id,
                project_id=payload.get("project_id"),
                name=payload.get("module_name") or payload.get("name"),
                description=payload.get("description"),
                steps=payload.get("steps") or [],
                status=payload.get("status") or "draft",
                default_dataset_id=payload.get("default_dataset_id"),
            )
            return jsonify(module)
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    @bp.route("/api/reusable-design/business-modules/<int:business_module_id>", methods=["DELETE"])
    def delete_reusable_business_module(business_module_id: int):
        conn = None
        try:
            actor, admin = _actor_scope()
            conn = get_db_connection()
            result = design_service.delete_business_module(
                conn,
                business_module_id=business_module_id,
                actor_email=actor.email,
                is_admin=admin,
            )
            return jsonify(result)
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    @bp.route("/api/reusable-design/business-modules/from-testcase", methods=["POST"])
    def promote_testcase_to_business_module():
        conn = None
        try:
            actor, admin = _actor_scope()
            payload = request.get_json(silent=True) or {}
            conn = get_db_connection()
            result = design_service.create_business_module_from_testcase(
                conn,
                testcase_id=int(payload["testcase_id"]),
                actor_email=actor.email,
                is_admin=admin,
                name=payload.get("module_name") or payload.get("name"),
                description=payload.get("description"),
                status=payload.get("status") or "active",
                parameterize_values=bool(payload.get("parameterize_values", True)),
                create_seed_dataset=bool(payload.get("create_seed_dataset", True)),
            )
            return jsonify(result), 201
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    @bp.route("/api/reusable-design/datasets", methods=["GET"])
    def get_design_datasets():
        conn = None
        try:
            actor, admin = _actor_scope()
            conn = get_db_connection()
            project_id = request.args.get("project_id", type=int)
            datasets = design_service.list_design_datasets(
                conn,
                actor_email=actor.email,
                is_admin=admin,
                project_id=project_id,
            )
            return jsonify({"datasets": datasets, "count": len(datasets)})
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    @bp.route("/api/reusable-design/datasets", methods=["POST"])
    def create_design_dataset():
        conn = None
        try:
            actor, admin = _actor_scope()
            payload = request.get_json(silent=True) or {}
            conn = get_db_connection()
            dataset = design_service.create_or_update_dataset(
                conn,
                actor_email=actor.email,
                is_admin=admin,
                dataset_id=None,
                project_id=payload.get("project_id"),
                name=payload.get("dataset_name") or payload.get("name"),
                description=payload.get("description"),
                data_payload=payload.get("data") or payload.get("preview"),
                schema_payload=payload.get("schema"),
            )
            return jsonify(dataset), 201
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    @bp.route("/api/reusable-design/datasets/<int:dataset_id>", methods=["PUT"])
    def update_design_dataset(dataset_id: int):
        conn = None
        try:
            actor, admin = _actor_scope()
            payload = request.get_json(silent=True) or {}
            conn = get_db_connection()
            dataset = design_service.create_or_update_dataset(
                conn,
                actor_email=actor.email,
                is_admin=admin,
                dataset_id=dataset_id,
                project_id=payload.get("project_id"),
                name=payload.get("dataset_name") or payload.get("name"),
                description=payload.get("description"),
                data_payload=payload.get("data") or payload.get("preview"),
                schema_payload=payload.get("schema"),
            )
            return jsonify(dataset)
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    @bp.route("/api/reusable-design/datasets/<int:dataset_id>", methods=["DELETE"])
    def delete_design_dataset(dataset_id: int):
        conn = None
        try:
            actor, admin = _actor_scope()
            conn = get_db_connection()
            result = design_service.delete_dataset(
                conn,
                dataset_id=dataset_id,
                actor_email=actor.email,
                is_admin=admin,
            )
            return jsonify(result)
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    @bp.route("/api/reusable-design/testcases/<int:testcase_id>/composition", methods=["GET"])
    def get_testcase_reusable_design(testcase_id: int):
        conn = None
        try:
            actor, admin = _actor_scope()
            conn = get_db_connection()
            composition = design_service.get_testcase_composition(
                conn,
                testcase_id=testcase_id,
                actor_email=actor.email,
                is_admin=admin,
            )
            return jsonify(composition)
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    @bp.route("/api/reusable-design/testcases/<int:testcase_id>/execution-datasets", methods=["GET"])
    def get_testcase_execution_datasets(testcase_id: int):
        conn = None
        try:
            actor, admin = _actor_scope()
            conn = get_db_connection()
            summary = design_service.get_testcase_execution_dataset_summary(
                conn,
                testcase_id=testcase_id,
                actor_email=actor.email,
                is_admin=admin,
            )
            return jsonify(summary)
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    @bp.route("/api/reusable-design/testcases/<int:testcase_id>/composition", methods=["POST"])
    def save_testcase_reusable_design(testcase_id: int):
        conn = None
        try:
            actor, admin = _actor_scope()
            payload = request.get_json(silent=True) or {}
            conn = get_db_connection()
            composition = design_service.save_testcase_composition(
                conn,
                testcase_id=testcase_id,
                items=payload.get("items") or [],
                actor_email=actor.email,
                is_admin=admin,
                sync_to_test_steps=bool(payload.get("sync_to_test_steps", True)),
            )
            return jsonify(composition)
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    @bp.route("/api/reusable-design/impact", methods=["GET"])
    def get_reusable_design_impact():
        conn = None
        try:
            actor, admin = _actor_scope()
            asset_type = request.args.get("asset_type", "").strip()
            if not asset_type:
                raise ValueError("asset_type is required")
            conn = get_db_connection()
            impact = design_service.compute_asset_impact(
                conn,
                asset_type=asset_type,
                asset_id=request.args.get("asset_id", type=int),
                page_name=request.args.get("page_name"),
                object_name=request.args.get("object_name"),
                actor_email=actor.email,
                is_admin=admin,
            )
            return jsonify(impact)
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    @bp.route("/api/reusable-design/versions", methods=["GET"])
    def get_reusable_design_versions():
        conn = None
        try:
            actor, admin = _actor_scope()
            asset_type = request.args.get("asset_type", "").strip()
            asset_id = request.args.get("asset_id", type=int)
            if not asset_type or asset_id is None:
                raise ValueError("asset_type and asset_id are required")

            conn = get_db_connection()
            versions = design_service.get_asset_versions(
                conn,
                asset_type=asset_type,
                asset_id=asset_id,
                limit=request.args.get("limit", type=int) or 20,
                actor_email=actor.email,
                is_admin=admin,
            )
            return jsonify({"versions": versions, "count": len(versions)})
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    # --- Phase 2: Version diff ---
    @bp.route("/api/reusable-design/versions/diff", methods=["GET"])
    def get_reusable_design_version_diff():
        conn = None
        try:
            actor, admin = _actor_scope()
            asset_type = request.args.get("asset_type", "").strip()
            asset_id = request.args.get("asset_id", type=int)
            from_version = request.args.get("from_version", type=int)
            to_version = request.args.get("to_version", type=int)
            if not asset_type or asset_id is None or from_version is None or to_version is None:
                raise ValueError("asset_type, asset_id, from_version, and to_version are required")

            conn = get_db_connection()
            diff = design_service.get_version_diff(
                conn,
                asset_type=asset_type,
                asset_id=asset_id,
                from_version=from_version,
                to_version=to_version,
                actor_email=actor.email,
                is_admin=admin,
            )
            return jsonify(diff)
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    # --- Phase 2: Version restore ---
    @bp.route("/api/reusable-design/versions/restore", methods=["POST"])
    def restore_reusable_design_version():
        conn = None
        try:
            actor, admin = _actor_scope()
            payload = request.get_json(silent=True) or {}
            asset_type = (payload.get("asset_type") or "").strip()
            asset_id = payload.get("asset_id")
            target_version = payload.get("target_version")
            if not asset_type or asset_id is None or target_version is None:
                raise ValueError("asset_type, asset_id, and target_version are required")

            conn = get_db_connection()
            result = design_service.restore_asset_version(
                conn,
                asset_type=asset_type,
                asset_id=int(asset_id),
                target_version=int(target_version),
                actor_email=actor.email,
                is_admin=admin,
            )
            return jsonify(result)
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    # --- Phase 2: Module governance status transitions ---
    @bp.route("/api/reusable-design/business-modules/<int:business_module_id>/status", methods=["PUT"])
    def transition_business_module_status(business_module_id: int):
        conn = None
        try:
            actor, admin = _actor_scope()
            payload = request.get_json(silent=True) or {}
            new_status = (payload.get("status") or "").strip()
            if not new_status:
                raise ValueError("status is required")

            conn = get_db_connection()
            result = design_service.transition_module_status(
                conn,
                business_module_id=business_module_id,
                new_status=new_status,
                actor_email=actor.email,
                is_admin=admin,
            )
            return jsonify(result)
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    # --- Phase 2: Governed object duplicate check ---
    @bp.route("/api/reusable-design/object-repository/check-duplicates", methods=["GET"])
    def check_governed_object_duplicates():
        conn = None
        try:
            actor, admin = _actor_scope()
            page_name = request.args.get("page_name", "").strip()
            object_name = request.args.get("object_name", "").strip()
            xpath = request.args.get("xpath", "").strip()
            exclude_id = request.args.get("exclude_id", type=int)
            if not page_name or not object_name:
                raise ValueError("page_name and object_name are required")

            conn = get_db_connection()
            result = design_service.check_governed_object_duplicates(
                conn,
                page_name=page_name,
                object_name=object_name,
                xpath=xpath,
                actor_email=actor.email,
                is_admin=admin,
                exclude_id=exclude_id,
            )
            return jsonify(result)
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    # --- Phase 2: Stale locator warnings ---
    @bp.route("/api/reusable-design/object-repository/stale-locators", methods=["GET"])
    def get_stale_locators():
        conn = None
        try:
            actor, admin = _actor_scope()
            conn = get_db_connection()
            stale = design_service.detect_stale_locators(
                conn,
                actor_email=actor.email,
                is_admin=admin,
                page_name=request.args.get("page_name"),
                threshold_days=request.args.get("threshold_days", type=int) or 30,
            )
            return jsonify({"stale_locators": stale, "count": len(stale)})
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    # --- Phase 2: Dataset execution preview ---
    @bp.route("/api/reusable-design/datasets/<int:dataset_id>/preview", methods=["GET", "POST"])
    def preview_dataset_execution(dataset_id: int):
        conn = None
        try:
            actor, admin = _actor_scope()
            if request.method == "POST":
                payload = request.get_json(silent=True) or {}
            else:
                payload = {}

            row_index = payload.get("row_index") or request.args.get("row_index", type=int)
            environment_overrides = payload.get("environment_overrides")

            conn = get_db_connection()
            result = design_service.preview_dataset_execution(
                conn,
                dataset_id=dataset_id,
                row_index=row_index,
                environment_overrides=environment_overrides,
                actor_email=actor.email,
                is_admin=admin,
            )
            return jsonify(result)
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()

    # --- Phase 2: Actionable impact sync ---
    @bp.route("/api/reusable-design/impact/sync", methods=["POST"])
    def apply_impact_sync():
        conn = None
        try:
            actor, admin = _actor_scope()
            payload = request.get_json(silent=True) or {}
            asset_type = (payload.get("asset_type") or "").strip()
            asset_id = payload.get("asset_id")
            if not asset_type or asset_id is None:
                raise ValueError("asset_type and asset_id are required")

            conn = get_db_connection()
            result = design_service.apply_impact_sync(
                conn,
                asset_type=asset_type,
                asset_id=int(asset_id),
                actor_email=actor.email,
                is_admin=admin,
                testcase_ids=payload.get("testcase_ids"),
            )
            return jsonify(result)
        except Exception as error:
            return _handle_error(error)
        finally:
            if conn:
                conn.close()
