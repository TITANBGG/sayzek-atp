"""Deterministic projection of train-only tool results for the T09 measurement."""

import json
from copy import deepcopy
from typing import Any

from sayzek.cascade.tools import validate_tool_calls_against_schema
from sayzek.scoring.state_match import _json_exact_equal, state_match_score

type Object = dict[str, Any]

# Only expose fields produced by the current operation. No per-item overrides.
_OUTPUTS = {
    "stok_durumu_sorgula": "stok_adedi stok_durumu enerji_sinifi",
    "stok_sorgula": "stok_miktari stok_durumu",
    "stok_raporu_getir": "stok_miktari stok_raporu_alindi",
    "raf_omru_kontrol_et": "raf_omru_kritik",
    "stok_aktarim_talebi_olustur": "aktarim_talebi_olusturuldu",
    "kutuphane_stok_sorgula": "stok_miktari",
    "butce_kalemi_guncelle": "butce_kesintisi",
    "arsiv_raporu_olustur": "rapor_olusturuldu",
    "transfer_olustur": "transfer_yapildi",
    "garanti_kapsamini_kontrol_et": "garanti_kapsaminda",
    "degisim_talebi_olustur": "degisim_talebi_no",
    "bildirim_gonder": "bildirim_gonderildi bildirim_durumu",
    "abone_dogrula": "abone_dogrulandi dogrulama_durumu abone_no abone_id",
    "acil_durum_plani_getir": "acil_plani_alindi",
    "onay_kaydet": "onay_durumu",
    "butce_revize_et": "butce butce_iade_giderleri",
    "tarife_sorgula": "mevcut_tarife",
    "tarife_guncelle": "guncel_tarife tarife",
    "onay_kaydi_olustur": "onay_kaydi_olusturuldu",
    "siparis_iptal_et": "siparis_durumu iptal_nedeni",
    "iade_kontrol_et": "iade_uygun iade_durumu",
    "iade_kosullarini_getir": "iade_kosullari",
    "aktarim_baslat": "aktarim_durumu",
    "siparis_durumu_sorgula": "siparis_durumu",
    "musteri_bildirimi_gonder": "bildirim_gonderildi",
    "verify_subscriber": "subscriber_verified",
    "update_tariff": "current_tariff update_effective_date tariff_code",
    "get_current_tariff": "current_tariff tariff_code",
    "calibration_record_lookup": "record_fetched",
    "subscriber_verify": "subscriber_verified",
    "tariff_update": "current_tariff tariff_updated",
    "approval_record_create": "approval_created",
    "check_subscriber_status": "subscriber_status",
    "verify_subscriber_identity": "verification_status",
    "update_tariff_plan": "current_tariff tariff_code",
    "record_approval": "approval_recorded approval_code",
    "log_approval_record": "approval_logged approval_status",
    "schedule_delivery": "delivery_date",
    "check_stock": "stock_checked last_stock",
    "transfer_stock": "transfer_completed",
    "get_budget_line": "budget_checked",
    "check_stock_level": "stock_checked",
    "transfer_funds": "funds_transferred",
    "update_budget_plan": "plan_updated",
    "send_notification": "notification_sent",
    "cancel_order": "order_status cancel_reason status refund_required",
    "get_order_details": "order_id",
    "lookup_order": "order_id",
    "order_lookup": "order_id",
    "return_eligibility_check": "return_status rejection_reason",
    "refund_status_check": "refund_status",
    "customs_declaration_lookup": "shipment_code",
    "document_completeness_check": "missing_documents",
    "shipment_release_approve": "approval_code declaration_status",
    "missing_document_request": "declaration_status",
    "energy_consumption_report": "energy_report_checked",
    "check_refund_eligibility": "refund_eligible",
    "check_return_eligibility": "return_eligibility return_status",
    "process_refund": "refund_processed refund_amount refund_status",
    "initiate_refund": "refund_status refund_amount refund_id",
    "notify_customer": "customer_notified",
    "get_maintenance_request": "request_id",
    "create_maintenance_request": "request_id urgency",
    "assign_technician": "assigned_technician technician_assigned technician_id scheduled_date",
    "reserve_part": "part_id reserved_part quantity",
    "update_request_status": "status",
    "reserve_spare_part": "parts_reserved",
    "check_warranty": "warranty_status",
    "order_replacement": "replacement_ordered status",
    "create_violation_record": "violation_id",
    "issue_stop_work_order": "stop_work_order_issued stop_duration_hours",
    "schedule_inspection": "inspection_id inspection_scheduled",
    "update_violation_status": "violation_status",
    "get_vardiya_info": "vardiya_info_retrieved",
    "update_task_status": "task_status_updated",
}


def reference_call(step: Object, index: int) -> Object:
    """Encode a reference step as an OpenAI call for schema checks and replay."""
    return {
        "id": f"call_{index}",
        "type": "function",
        "function": {
            "name": step["name"],
            "arguments": json.dumps(step["arguments"], ensure_ascii=False),
        },
    }


def _effects(spec: Object) -> list[Object]:
    """Reject incomplete contracts before sampling instead of guessing missing values."""
    final = spec["expected_final_state"]
    initial = spec["initial_state"]
    known = {k for k, v in final.items() if k in initial and _json_exact_equal(v, initial[k])}
    effects: list[Object] = []
    names = {step["name"] for step in spec["expected_tool_trace"]}
    for step in spec["expected_tool_trace"]:
        tool = step["name"]
        fields = _OUTPUTS.get(tool, "").split()
        if tool == "kutuphane_stok_sorgula":
            fields.append("stok_miktari_" + str(step["arguments"].get("sube_kodu")))
        delta = {k: final[k] for k in fields if k in final}
        if tool == "get_current_tariff" and "update_tariff" in names:
            delta = {k: initial[k] for k in fields if k in initial}
        if tool == "initiate_refund" and "refund_status_check" in names:
            delta.pop("refund_status", None)
        # Repeated status updates must report their own explicit intermediate value.
        if tool == "update_request_status" and "status" in step["arguments"]:
            delta["status"] = step["arguments"]["status"]
        if not delta:
            raise ValueError("No identifiable tool result")
        effects.append(delta)
        known.update(delta)
    if known != set(final) or not effects:
        raise ValueError("The trace cannot explain the final state")
    return effects


class ToolEpisode:
    """Track observable state, counting failed calls against the same step cap."""

    def __init__(self, spec: Object) -> None:
        self.spec = spec
        self.expected: list[Object] = spec["expected_tool_trace"]
        self.effects = _effects(spec)
        self.state = {
            k: deepcopy(v)
            for k, v in spec["initial_state"].items()
            if k in spec["expected_final_state"]
        }
        self.calls: list[Object] = []
        self.errors = 0
        self.position = 0

    @property
    def done(self) -> bool:
        """Return whether the whole reference was executed."""
        return self.position == len(self.expected)

    @property
    def exhausted(self) -> bool:
        """Count every attempted tool operation, including schema failures."""
        return len(self.calls) >= 2 * len(self.expected)

    def _error(self, reason: str) -> Object:
        self.errors += 1
        return {"error": reason}

    def execute(self, call: Object) -> Object:
        """Apply exactly the next expected call, never exposing future results."""
        if self.exhausted:
            return self._error("step_limit")
        self.calls.append(deepcopy(call))
        tools = self.spec["tools"]
        fn = call.get("function")
        if isinstance(fn, dict) and fn.get("name") not in [t["function"]["name"] for t in tools]:
            return self._error("unknown_tool")
        validation = validate_tool_calls_against_schema(
            {"choices": [{"message": {"tool_calls": [call]}}]}, tools, tool_choice="required"
        )
        if not validation.valid or not isinstance(fn, dict):
            return self._error("invalid_schema")
        actual = {"name": fn["name"], "arguments": json.loads(fn["arguments"])}
        if self.done or not _json_exact_equal(actual, self.expected[self.position]):
            return self._error("unexpected_call")
        result = self.effects[self.position]
        self.state.update(deepcopy(result))
        self.position += 1
        return deepcopy(result)

    def score(self) -> float:
        """Require both exact full trace and exact observable state, with no errors."""
        if not self.done or self.errors:
            return 0.0
        return min(
            state_match_score({"final_state": self.state}, self.spec),
            state_match_score("", self.spec, tools=self.spec["tools"], tool_calls_json=self.calls),
        )
