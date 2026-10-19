package com.liferpg.sync.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.liferpg.sync.Api
import com.liferpg.sync.FastGoalWorker
import com.liferpg.sync.FastInfo
import com.liferpg.sync.FastStageInfo
import com.liferpg.sync.FastsOverview
import com.liferpg.sync.formatHours
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

private val CLOCK = DateTimeFormatter.ofPattern("HH:mm")
private val DAY_CLOCK = DateTimeFormatter.ofPattern("EEE HH:mm")
private val DAY = DateTimeFormatter.ofPattern("EEE d MMM")

private fun local(iso: String) = OffsetDateTime.parse(iso).atZoneSameInstant(ZoneId.systemDefault())

/** Fasting: start an intermittent or extended fast, watch it run, end it; past fasts below. */
@Composable
fun FastingScreen(api: Api) {
    val data = rememberLoader { api.fasts() }
    val context = LocalContext.current
    val levelState = LocalLevel.current
    val scope = rememberCoroutineScope()
    var message by remember { mutableStateOf<String?>(null) }
    fun act(done: String, action: suspend () -> Unit) {
        scope.launch {
            runCatching { action() }
                .onSuccess { message = done; data.reload(); levelState?.refresh() }
                .onFailure { message = "❌ ${it.message}" }
        }
    }
    LoadView(data) { overview ->
        // Keep the "goal reached" notification in step with the fast that's running
        LaunchedEffect(overview.active?.id, overview.active?.goalEnd) {
            FastGoalWorker.schedule(context, overview.active, overview.active?.windowCloses?.let { local(it).format(CLOCK) })
        }
        FastingContent(
            overview, message,
            onStart = { kind, hours, startedAt ->
                act("✓ Fast started") {
                    api.startFast(JSONObject().put("kind", kind).put("goal_hours", hours).apply { startedAt?.let { put("started_at", it) } })
                }
            },
            onEnd = { fast -> act(if (fast.hoursAt(Instant.now()) >= fast.goalHours) "🎉 Fast completed" else "Fast ended early") { api.endFast(fast.id) } },
            onMoveStart = { fast, startedAt -> act("✓ Start time changed") { api.updateFast(fast.id, JSONObject().put("started_at", startedAt)) } },
            onDelete = { fast -> act("Fast deleted") { api.deleteFast(fast.id) } },
        )
    }
}

@Composable
internal fun FastingContent(
    overview: FastsOverview,
    message: String? = null,
    now: Instant? = null,  // fixed in screenshot tests; ticks every second otherwise
    onStart: (kind: String, hours: Double, startedAt: String?) -> Unit = { _, _, _ -> },
    onEnd: (FastInfo) -> Unit = {},
    onMoveStart: (FastInfo, String) -> Unit = { _, _ -> },
    onDelete: (FastInfo) -> Unit = {},
) {
    var tick by remember { mutableStateOf(now ?: Instant.now()) }
    if (now == null) {
        LaunchedEffect(Unit) {
            while (true) {
                tick = Instant.now()
                delay(1000)
            }
        }
    }
    Column(Modifier.verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Text("FASTING", style = MaterialTheme.typography.headlineLarge, color = Rpg.Accent)
        val active = overview.active
        if (active != null) ActiveFast(active, tick, overview.stages, onEnd, onMoveStart, onDelete) else StartFast(overview, onStart)
        message?.let { Text(it, color = if (it.startsWith("❌")) Rpg.Bad else Rpg.Good, fontSize = 13.sp) }

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("Completed" to "${overview.completed}", "This week" to "${overview.thisWeek}", "Longest" to formatHours(overview.longestHours))
                .forEach { (label, value) ->
                    Column(Modifier.weight(1f).background(Rpg.SurfaceHigh, RoundedCornerShape(12.dp)).padding(10.dp)) {
                        Text(label.uppercase(), color = Rpg.Muted, fontSize = 10.sp, fontWeight = FontWeight.Black, letterSpacing = 1.sp)
                        Text(value, fontWeight = FontWeight.Black, fontSize = 18.sp)
                    }
                }
        }

        SectionTitle("What happens when")
        HudCard {
            val h = active?.hoursAt(tick)
            overview.stages.forEach { s ->
                val here = h != null && h >= s.atHours && overview.stages.none { it.atHours > s.atHours && h >= it.atHours }
                Row(verticalAlignment = Alignment.Top) {
                    Text(formatHours(s.atHours), Modifier.width(44.dp), color = if (here) Rpg.Accent else Rpg.Muted, fontWeight = FontWeight.Black, fontSize = 13.sp)
                    Column(Modifier.weight(1f)) {
                        Text(s.name, fontWeight = if (here) FontWeight.Black else FontWeight.Bold, color = if (here) Rpg.Accent else Rpg.Text, fontSize = 14.sp)
                        Text(s.detail, color = Rpg.Muted, fontSize = 12.sp)
                    }
                }
            }
            Text("General guidance; bodies differ. Fasting longer than a day isn't for everyone: check with a doctor if you have a condition, take medication, or are pregnant.",
                color = Rpg.Muted, fontSize = 11.sp)
        }

        if (overview.history.isNotEmpty()) {
            SectionTitle("Past fasts")
            HudCard {
                overview.history.take(20).forEach { f ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(if (f.completed == true) "✅" else "⏹️", Modifier.width(30.dp))
                        Column(Modifier.weight(1f)) {
                            Text("${formatHours(f.hours)} of ${formatHours(f.goalHours)} · ${if (f.kind == "extended") "Extended" else "Intermittent"}", fontWeight = FontWeight.Bold, fontSize = 14.sp)
                            Text("${local(f.startedAt).format(DAY_CLOCK)} → ${f.endedAt?.let { local(it).format(DAY_CLOCK) }}", color = Rpg.Muted, fontSize = 12.sp)
                        }
                        TextButton(onClick = { onDelete(f) }) { Text("✕", color = Rpg.Muted) }
                    }
                }
            }
        }
    }
}

/** The running fast: a ring filling toward the goal, the time so far, the stage, the eating window */
@Composable
private fun ActiveFast(fast: FastInfo, now: Instant, stages: List<FastStageInfo>, onEnd: (FastInfo) -> Unit, onMoveStart: (FastInfo, String) -> Unit, onDelete: (FastInfo) -> Unit) {
    val h = fast.hoursAt(now)
    val done = h >= fast.goalHours
    val color = if (done) Rpg.Good else if (fast.kind == "extended") Rpg.Gold else Rpg.Accent
    var confirmEnd by remember { mutableStateOf(false) }
    var moving by remember { mutableStateOf(false) }
    val stage = stageAt(h, stages)
    HudCard {
        Text(
            if (fast.kind == "extended") "EXTENDED FAST · ${formatHours(fast.goalHours)}" else "INTERMITTENT · ${formatHours(fast.goalHours)} : ${formatHours(24 - fast.goalHours)}",
            color = color, fontWeight = FontWeight.Black, fontSize = 13.sp, letterSpacing = 1.sp,
        )
        Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
            Box(Modifier.size(210.dp), contentAlignment = Alignment.Center) {
                Canvas(Modifier.size(210.dp)) {
                    val stroke = 16.dp.toPx()
                    val inset = stroke / 2
                    val arc = Size(size.width - stroke, size.height - stroke)
                    drawArc(Rpg.SurfaceHigh, 0f, 360f, false, Offset(inset, inset), arc, style = Stroke(stroke))
                    drawArc(
                        Brush.sweepGradient(listOf(color.copy(alpha = 0.6f), color, color.copy(alpha = 0.6f))), -90f,
                        360f * (h / fast.goalHours).toFloat().coerceIn(0f, 1f), false, Offset(inset, inset), arc, style = Stroke(stroke, cap = StrokeCap.Round),
                    )
                }
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Text(if (done) "GOAL REACHED" else "FASTING", color = if (done) Rpg.Good else Rpg.Muted, fontSize = 11.sp, fontWeight = FontWeight.Black, letterSpacing = 2.sp)
                    Text(clock(h), fontSize = 38.sp, fontWeight = FontWeight.Black, fontFamily = FontFamily.Monospace)
                    Text("of ${formatHours(fast.goalHours)} · ${(100 * h / fast.goalHours).toInt()}%", color = Rpg.Muted, fontSize = 13.sp)
                }
            }
        }
        Text("Started ${local(fast.startedAt).format(DAY_CLOCK)} · goal ${local(fast.goalEnd).format(DAY_CLOCK)}" +
            if (!done) " (in ${clock(fast.goalHours - h).substringBeforeLast(":")})" else "",
            color = Rpg.Muted, fontSize = 13.sp, textAlign = TextAlign.Center, modifier = Modifier.fillMaxWidth())
        Column(Modifier.fillMaxWidth().background(Rpg.SurfaceHigh, RoundedCornerShape(14.dp)).padding(12.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text("NOW · ${stage.first.uppercase()}", color = color, fontWeight = FontWeight.Black, fontSize = 12.sp, letterSpacing = 1.sp)
            Text(stage.second, fontSize = 13.sp)
            stage.third?.let { Text(it, color = Rpg.Muted, fontSize = 12.sp) }
        }
        if (fast.windowOpens != null && fast.windowCloses != null) {
            Text("🍽️ Eating window: ${local(fast.windowOpens).format(CLOCK)}–${local(fast.windowCloses).format(CLOCK)}", fontWeight = FontWeight.Bold, fontSize = 14.sp)
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = { if (done) onEnd(fast) else confirmEnd = true }, modifier = Modifier.weight(1f)) { Text(if (done) "Break the fast 🍽️" else "End fast") }
            OutlinedButton(onClick = { moving = true }) { Text("Change start") }
        }
        TextButton(onClick = { onDelete(fast) }) { Text("Delete this fast", color = Rpg.Bad) }
    }
    if (confirmEnd) {
        AlertDialog(
            onDismissRequest = { confirmEnd = false },
            containerColor = Rpg.Surface,
            title = { Text("End early?") },
            text = { Text("You're at ${formatHours(Math.round(h * 4) / 4.0)} of ${formatHours(fast.goalHours)}. It's saved, but only fasts that reach their goal count as completed (XP, streaks, achievements).") },
            confirmButton = { TextButton(onClick = { confirmEnd = false; onEnd(fast) }) { Text("End it", color = Rpg.Bad) } },
            dismissButton = { TextButton(onClick = { confirmEnd = false }) { Text("Keep going") } },
        )
    }
    if (moving) {
        StartTimeDialog(
            title = "When did this fast start?",
            onPick = { iso -> moving = false; onMoveStart(fast, iso) },
            onDismiss = { moving = false },
        )
    }
}

/** No fast running: pick intermittent or extended, a preset, and start now or at an earlier time */
@Composable
private fun StartFast(overview: FastsOverview, onStart: (String, Double, String?) -> Unit) {
    var kind by remember { mutableStateOf("intermittent") }
    val presets = overview.presets[kind].orEmpty()
    var hours by remember(kind) { mutableStateOf(presets.getOrNull(1)?.hours ?: presets.firstOrNull()?.hours ?: 16.0) }
    var earlier by remember { mutableStateOf(false) }
    HudCard {
        SectionTitle("Start a fast")
        ChoiceChips(listOf("intermittent" to "🌗 Intermittent", "extended" to "🌑 Extended"), kind) { kind = it }
        Text(
            if (kind == "intermittent") "A daily eating window: fast for the first number of hours, eat in the rest."
            else "24 hours or more on water (plus tea, black coffee and electrolytes).",
            color = Rpg.Muted, fontSize = 13.sp,
        )
        ChoiceChips(presets.map { it.hours to it.name }, hours) { hours = it }
        presets.firstOrNull { it.hours == hours }?.let { Text(it.note, color = Rpg.Muted, fontSize = 12.sp) }
        val ends = Instant.now().plusSeconds((hours * 3600).toLong()).atZone(ZoneId.systemDefault())
        Text("Started now, it ends ${ends.format(DAY_CLOCK)}" + if (kind == "intermittent") ", then you eat until ${ends.plusHours((24 - hours).toLong()).format(CLOCK)}." else ".",
            fontSize = 13.sp)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = { onStart(kind, hours, null) }, modifier = Modifier.weight(1f)) { Text("Start now") }
            OutlinedButton(onClick = { earlier = true }) { Text("Started earlier") }
        }
    }
    if (earlier) {
        StartTimeDialog(
            title = "When did you last eat?",
            onPick = { iso -> earlier = false; onStart(kind, hours, iso) },
            onDismiss = { earlier = false },
        )
    }
}

/** A start time as HH:MM: today, or yesterday if that's still to come */
@Composable
private fun StartTimeDialog(title: String, onPick: (String) -> Unit, onDismiss: () -> Unit) {
    var text by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Rpg.Surface,
        title = { Text(title) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                ChoiceChips(listOf(1, 2, 3, 4, 6).map { it to "${it}h ago" }, null) { ago ->
                    onPick(OffsetDateTime.now().minusHours(ago.toLong()).withNano(0).toString())
                }
                OutlinedTextField(text, { text = it.take(5) }, label = { Text("Or a time, e.g. 20:30") }, singleLine = true)
                error?.let { Text(it, color = Rpg.Bad, fontSize = 12.sp) }
            }
        },
        confirmButton = {
            TextButton(onClick = {
                val time = runCatching { LocalTime.parse(text.trim().padStart(5, '0')) }.getOrNull()
                if (time == null) {
                    error = "Enter a time like 20:30"
                } else {
                    var at = LocalDate.now().atTime(time).atZone(ZoneId.systemDefault())
                    if (at.toInstant().isAfter(Instant.now())) at = at.minusDays(1)  // 22:00 typed at 08:00 = last night
                    onPick(at.toOffsetDateTime().withNano(0).toString())
                }
            }) { Text("Use this time") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

/** "12:34:56" from hours */
internal fun clock(hours: Double): String {
    val seconds = (hours.coerceAtLeast(0.0) * 3600).toLong()
    return "%d:%02d:%02d".format(seconds / 3600, seconds % 3600 / 60, seconds % 60)
}

/** The stage at [h] hours, what it means, and when the next one starts */
internal fun stageAt(h: Double, stages: List<FastStageInfo>): Triple<String, String, String?> {
    val current = stages.lastOrNull { h >= it.atHours } ?: return Triple("Fasting", "", null)
    val next = stages.firstOrNull { it.atHours > h }
    return Triple(current.name, current.detail, next?.let { "Next: ${it.name} at ${formatHours(it.atHours)}" })
}

/** On Character: the fast that's running, as a compact bar */
@Composable
internal fun FastingBadge(fast: FastInfo, onOpen: () -> Unit) {
    var tick by remember { mutableStateOf(Instant.now()) }
    LaunchedEffect(Unit) {
        while (true) {
            tick = Instant.now()
            delay(30_000)
        }
    }
    val h = fast.hoursAt(tick)
    HudCard(Modifier.clickable(onClick = onOpen)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("⏳", fontSize = 22.sp)
            Column(Modifier.weight(1f).padding(start = 10.dp)) {
                Text("FASTING · ${formatHours(Math.floor(h * 4) / 4)} of ${formatHours(fast.goalHours)}", fontWeight = FontWeight.Black, fontSize = 14.sp)
                Text(if (h >= fast.goalHours) "Goal reached: break it when you eat" else "Goal at ${local(fast.goalEnd).format(CLOCK)}", color = Rpg.Muted, fontSize = 12.sp)
            }
        }
        Meter((h / fast.goalHours).toFloat().coerceIn(0f, 1f), if (h >= fast.goalHours) Rpg.Good else Rpg.Accent)
    }
}

