package com.liferpg.sync.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.liferpg.sync.Api
import com.liferpg.sync.Finances
import com.liferpg.sync.Subscription
import com.liferpg.sync.money
import com.liferpg.sync.whenText
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.time.LocalDate
import java.time.format.DateTimeFormatter

private val DUE = DateTimeFormatter.ofPattern("EEE d MMM")

/** Manage finances: your subscriptions and recurring bills, what they cost, and when each is due. */
@Composable
fun FinancesScreen(api: Api) {
    val data = rememberLoader { api.finances() }
    var shown by remember { mutableStateOf<Finances?>(null) }
    val scope = rememberCoroutineScope()
    var message by remember { mutableStateOf<String?>(null) }
    fun act(done: String, action: suspend () -> Finances) {
        scope.launch {
            runCatching { action() }
                .onSuccess { shown = it; message = done }
                .onFailure { message = "❌ ${it.message}" }
        }
    }
    LoadView(data) { loaded ->
        FinancesContent(
            shown ?: loaded, message,
            onSave = { id, body -> act(if (id == null) "✓ Added" else "✓ Saved") { if (id == null) api.addSubscription(body) else api.updateSubscription(id, body) } },
            onPaid = { sub -> act("✓ ${sub.name} paid") { api.subscriptionPaid(sub.id) } },
            onDelete = { sub -> act("${sub.name} deleted") { api.deleteSubscription(sub.id) } },
        )
    }
}

@Composable
internal fun FinancesContent(
    finances: Finances,
    message: String? = null,
    onSave: (Int?, JSONObject) -> Unit = { _, _ -> },
    onPaid: (Subscription) -> Unit = {},
    onDelete: (Subscription) -> Unit = {},
) {
    var editing by remember { mutableStateOf<Subscription?>(null) }
    var adding by remember { mutableStateOf(false) }
    var confirmDelete by remember { mutableStateOf<Subscription?>(null) }
    Column(Modifier.verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Text("MANAGE FINANCES", style = MaterialTheme.typography.headlineLarge, color = Rpg.Accent)
        Text("Your subscriptions and recurring bills: what each costs and when it's due. Reminders come the morning before.", color = Rpg.Muted, fontSize = 13.sp)

        // What it all costs, per currency
        HudCard {
            if (finances.monthly.isEmpty()) {
                Text("Nothing added yet.", color = Rpg.Muted)
            } else {
                Text("A MONTH", color = Rpg.Muted, fontSize = 11.sp, fontWeight = FontWeight.Black, letterSpacing = 1.sp)
                finances.monthly.forEach { (cur, amount) -> Text(money(amount, cur), fontWeight = FontWeight.Black, fontSize = 26.sp) }
                Text(
                    "A year: " + finances.yearly.entries.joinToString(" + ") { money(it.value, it.key) } +
                        " · next 30 days: " + finances.next30.entries.joinToString(" + ") { money(it.value, it.key) }.ifEmpty { "nothing" },
                    color = Rpg.Muted, fontSize = 13.sp,
                )
                Text("${finances.active} active", color = Rpg.Muted, fontSize = 12.sp)
            }
        }
        message?.let { Text(it, color = if (it.startsWith("❌")) Rpg.Bad else Rpg.Good, fontSize = 13.sp) }

        if (adding || editing != null) {
            SubscriptionForm(finances, editing, onSave = { body -> onSave(editing?.id, body); adding = false; editing = null }, onCancel = { adding = false; editing = null })
        } else {
            Button(onClick = { adding = true }, modifier = Modifier.fillMaxWidth()) { Text("+ Add a subscription or bill") }
        }

        if (finances.upcoming.isNotEmpty()) {
            SectionTitle("Next 30 days")
            HudCard {
                finances.upcoming.take(12).forEach { u ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(LocalDate.parse(u.date).format(DUE), Modifier.width(92.dp), color = if (u.daysUntil < 0) Rpg.Bad else Rpg.Muted, fontSize = 13.sp)
                        Text(u.name, Modifier.weight(1f), fontSize = 14.sp)
                        Text(money(u.amount, u.currency), fontWeight = FontWeight.Bold, fontSize = 14.sp)
                    }
                }
            }
        }

        if (finances.subscriptions.isNotEmpty()) {
            SectionTitle("All · soonest first")
            finances.subscriptions.forEach { sub ->
                SubscriptionCard(sub, onEdit = { editing = sub }, onPaid = { onPaid(sub) }, onDelete = { confirmDelete = sub })
            }
        }

        if (finances.byCategory.size > 1) {
            SectionTitle("By category · a month")
            HudCard {
                finances.byCategory.forEach { (category, amounts) ->
                    Row {
                        Text(category, Modifier.weight(1f), fontSize = 14.sp)
                        Text(amounts.entries.joinToString(" + ") { money(it.value, it.key) }, fontWeight = FontWeight.Bold, fontSize = 14.sp)
                    }
                }
            }
        }
    }
    confirmDelete?.let { sub ->
        ConfirmDialog("Delete ${sub.name}?", "It's removed from your list and totals.", "Delete",
            onConfirm = { confirmDelete = null; onDelete(sub) }, onDismiss = { confirmDelete = null })
    }
}

@Composable
private fun SubscriptionCard(sub: Subscription, onEdit: () -> Unit, onPaid: () -> Unit, onDelete: () -> Unit) {
    val color = when (sub.status) {
        "overdue" -> Rpg.Bad
        "today", "soon" -> Rpg.Gold
        "paused" -> Rpg.Outline
        else -> Rpg.Outline
    }
    Column(
        Modifier.fillMaxWidth().border(1.dp, color, RoundedCornerShape(16.dp)).background(Rpg.Surface, RoundedCornerShape(16.dp))
            .clickable(onClick = onEdit).padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(sub.name, fontWeight = FontWeight.Black, fontSize = 16.sp, color = if (sub.active) Rpg.Text else Rpg.Muted)
                Text(listOfNotNull(sub.category, sub.cycleLabel, if (sub.autopay) "automatic" else "paid by hand").joinToString(" · "), color = Rpg.Muted, fontSize = 12.sp)
            }
            Column(horizontalAlignment = Alignment.End) {
                Text(money(sub.amount, sub.currency), fontWeight = FontWeight.Black, fontSize = 16.sp)
                if (sub.cycle != "monthly") Text("${money(sub.monthly, sub.currency)} a month", color = Rpg.Muted, fontSize = 11.sp)
            }
        }
        Text(
            if (!sub.active) "Paused" else "Due ${LocalDate.parse(sub.nextDue).format(DUE)} · ${whenText(sub.daysUntil)}",
            color = if (sub.status == "later") Rpg.Muted else color, fontWeight = if (sub.status in setOf("overdue", "today", "soon")) FontWeight.Bold else FontWeight.Normal, fontSize = 13.sp,
        )
        sub.note?.let { Text(it, color = Rpg.Muted, fontSize = 12.sp) }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            if (sub.active && (!sub.autopay || sub.status in setOf("overdue", "today"))) OutlinedButton(onClick = onPaid) { Text("Mark paid") }
            TextButton(onClick = onEdit) { Text("Edit") }
            TextButton(onClick = onDelete) { Text("Delete", color = Rpg.Bad) }
        }
    }
}

/** Add or edit one: name, amount, currency, how often, next due date, category, automatic or by hand */
@Composable
private fun SubscriptionForm(finances: Finances, existing: Subscription?, onSave: (JSONObject) -> Unit, onCancel: () -> Unit) {
    var name by remember { mutableStateOf(existing?.name.orEmpty()) }
    var amount by remember { mutableStateOf(existing?.amount?.let { if (it % 1.0 == 0.0) it.toLong().toString() else it.toString() }.orEmpty()) }
    var currency by remember { mutableStateOf(existing?.currency ?: finances.currency) }
    var cycle by remember { mutableStateOf(existing?.cycle ?: "monthly") }
    var due by remember { mutableStateOf(existing?.nextDue?.let(LocalDate::parse) ?: LocalDate.now().plusDays(1)) }
    var category by remember { mutableStateOf(existing?.category) }
    var note by remember { mutableStateOf(existing?.note.orEmpty()) }
    var autopay by remember { mutableStateOf(existing?.autopay ?: true) }
    var active by remember { mutableStateOf(existing?.active ?: true) }
    var remind by remember { mutableStateOf(existing?.remindDays ?: 2) }
    var picking by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    HudCard {
        SectionTitle(if (existing == null) "New subscription or bill" else "Edit ${existing.name}")
        TextInput(name, { name = it.take(80) }, "Name, e.g. Netflix")
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Column(Modifier.weight(2f)) { TextInput(amount, { amount = it }, "Amount", numeric = true) }
            Column(Modifier.weight(1f)) { TextInput(currency, { currency = it.uppercase().take(3) }, "Currency") }
        }
        Text("How often", color = Rpg.Muted, fontSize = 12.sp)
        ChoiceChips(finances.cycles, cycle) { cycle = it }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Next due", color = Rpg.Muted, fontSize = 12.sp)
                Text(due.format(DUE) + " · " + whenText(java.time.temporal.ChronoUnit.DAYS.between(LocalDate.now(), due).toInt()), fontWeight = FontWeight.Bold)
            }
            OutlinedButton(onClick = { picking = true }) { Text("Pick date") }
        }
        Text("Category", color = Rpg.Muted, fontSize = 12.sp)
        ChoiceChips(finances.categories.map { it to it }, category) { category = if (category == it) null else it }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Charged automatically", fontWeight = FontWeight.Bold)
                Text(if (autopay) "Moves to the next date by itself" else "Stays overdue until you mark it paid", color = Rpg.Muted, fontSize = 12.sp)
            }
            Switch(checked = autopay, onCheckedChange = { autopay = it }, colors = SwitchDefaults.colors(checkedTrackColor = Rpg.Accent))
        }
        Text("Remind me", color = Rpg.Muted, fontSize = 12.sp)
        ChoiceChips(listOf(0 to "On the day", 1 to "1 day before", 2 to "2 days", 3 to "3 days", 7 to "A week"), remind) { remind = it }
        if (existing != null) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Active (off = paused, left out of totals)", Modifier.weight(1f))
                Switch(checked = active, onCheckedChange = { active = it }, colors = SwitchDefaults.colors(checkedTrackColor = Rpg.Accent))
            }
        }
        TextInput(note, { note = it.take(200) }, "Note (optional), e.g. which card")
        error?.let { Text("❌ $it", color = Rpg.Bad, fontSize = 13.sp) }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = {
                val value = amount.trim().replace(",", ".").toDoubleOrNull()
                error = when {
                    name.isBlank() -> "Give it a name"
                    value == null || value < 0 -> "Enter the amount"
                    !Regex("[A-Z]{3}").matches(currency) -> "Currency is 3 letters, e.g. GEL, USD, EUR"
                    else -> null
                }
                if (error == null) {
                    onSave(
                        JSONObject().put("name", name.trim()).put("amount", value).put("currency", currency).put("cycle", cycle)
                            .put("next_due", due.toString()).put("category", category ?: JSONObject.NULL)
                            .put("note", note.trim().ifEmpty { null } ?: JSONObject.NULL)
                            .put("autopay", autopay).put("remind_days", remind).apply { if (existing != null) put("active", active) },
                    )
                }
            }, modifier = Modifier.weight(1f)) { Text(if (existing == null) "Add" else "Save") }
            OutlinedButton(onClick = onCancel) { Text("Cancel") }
        }
    }
    if (picking) {
        DatePick(due, LocalDate.now().plusYears(5), onPick = { due = it; picking = false }, onDismiss = { picking = false })
    }
}
