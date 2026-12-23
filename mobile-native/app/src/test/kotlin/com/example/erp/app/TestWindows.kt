package com.example.erp.app

import com.example.erp.core.DecisionWindows
import com.example.erp.core.SignedDecision

/** P311: a start answer's `decision_windows` for tests written before it: every signed call of no kind, 24 hours; P368: a setting and a block `admin_late`. */
object TestWindows {
    private fun answer(other: Int, adminLate: Boolean): Map<String, Any?> = mapOf(
        "hours" to mapOf("other" to other) + if (adminLate) mapOf("admin_late" to minOf(other, 24)) else emptyMap(),
        "methods" to SignedDecision.METHODS.associateWith { if (adminLate && it in SignedDecision.ADMIN_LATE) "admin_late" else "other" },
        "documents" to emptyMap<String, String>(), "by_document" to "by_document",
    )
    val ANSWER: Map<String, Any?> = answer(24, adminLate = true)
    val ALL: DecisionWindows = DecisionWindows.parse(ANSWER)

    /** `decision_resend_hours` at its most. */
    val HOURS_72: DecisionWindows = DecisionWindows.parse(answer(72, adminLate = true))

    /** A server from before P368. */
    val OLDER: DecisionWindows = DecisionWindows.parse(answer(72, adminLate = false))
    val JSON: String = org.json.JSONObject(ANSWER).toString()
}
