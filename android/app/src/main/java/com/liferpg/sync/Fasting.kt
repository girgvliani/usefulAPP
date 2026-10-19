package com.liferpg.sync

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import org.json.JSONObject
import java.time.Duration
import java.time.Instant
import java.time.OffsetDateTime
import java.util.concurrent.TimeUnit

// ---- Fasting: intermittent (a daily eating window) and extended (24 h or more)

data class FastStage(val name: String, val detail: String, val nextAt: Double?, val nextName: String?)

/** One fast; times are ISO-8601 with an offset. completed is null while it's running. */
data class FastInfo(
    val id: Int,
    val kind: String,
    val goalHours: Double,
    val startedAt: String,
    val endedAt: String?,
    val goalEnd: String,
    val hours: Double,
    val completed: Boolean?,
    val active: Boolean,
    val stage: FastStage,
    val windowOpens: String?,
    val windowCloses: String?,
) {
    val start: Instant get() = OffsetDateTime.parse(startedAt).toInstant()
    val goal: Instant get() = OffsetDateTime.parse(goalEnd).toInstant()
    /** Hours fasted by [now] (the server's figure once it's over) */
    fun hoursAt(now: Instant): Double = if (active) Duration.between(start, now).toMillis() / 3_600_000.0 else hours
}

data class FastPreset(val name: String, val hours: Double, val note: String)

data class FastStageInfo(val atHours: Double, val name: String, val detail: String)

data class FastsOverview(
    val active: FastInfo?,
    val history: List<FastInfo>,
    val presets: Map<String, List<FastPreset>>,
    val stages: List<FastStageInfo>,
    val completed: Int,
    val thisWeek: Int,
    val longestHours: Double,
)

private fun JSONObject.str(key: String): String? = if (isNull(key)) null else getString(key)

fun parseFast(j: JSONObject): FastInfo {
    val stage = j.getJSONObject("stage")
    val next = stage.optJSONObject("next")
    val window = j.optJSONObject("eating_window")
    return FastInfo(
        id = j.getInt("id"),
        kind = j.getString("kind"),
        goalHours = j.getDouble("goal_hours"),
        startedAt = j.getString("started_at"),
        endedAt = j.str("ended_at"),
        goalEnd = j.getString("goal_end"),
        hours = j.getDouble("hours"),
        completed = if (j.isNull("completed")) null else j.getBoolean("completed"),
        active = j.getBoolean("active"),
        stage = FastStage(stage.getString("name"), stage.getString("detail"), next?.getDouble("at_hours"), next?.getString("name")),
        windowOpens = window?.getString("opens"),
        windowCloses = window?.getString("closes"),
    )
}

fun parseFastsOverview(j: JSONObject): FastsOverview {
    val presets = j.getJSONObject("presets")
    val history = j.getJSONArray("history")
    val stages = j.getJSONArray("stages")
    val totals = j.getJSONObject("totals")
    return FastsOverview(
        active = j.optJSONObject("active")?.let(::parseFast),
        history = (0 until history.length()).map { parseFast(history.getJSONObject(it)) },
        presets = presets.keys().asSequence().associateWith { kind ->
            val list = presets.getJSONArray(kind)
            (0 until list.length()).map { list.getJSONObject(it).let { p -> FastPreset(p.getString("name"), p.getDouble("hours"), p.getString("note")) } }
        },
        stages = (0 until stages.length()).map { stages.getJSONObject(it).let { s -> FastStageInfo(s.getDouble("at_hours"), s.getString("name"), s.getString("detail")) } },
        completed = totals.getInt("completed"),
        thisWeek = totals.getInt("this_week"),
        longestHours = totals.getDouble("longest_hours"),
    )
}

/** A notification when the running fast reaches its goal; rescheduled whenever the fast changes. */
class FastGoalWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {

    override suspend fun doWork(): Result {
        val hours = inputData.getDouble(KEY_HOURS, 0.0)
        val window = inputData.getString(KEY_WINDOW)
        val allowed = Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
            ContextCompat.checkSelfPermission(applicationContext, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
        if (!allowed) return Result.success()
        applicationContext.getSystemService(NotificationManager::class.java)
            .createNotificationChannel(NotificationChannel(CHANNEL, "Fasting", NotificationManager.IMPORTANCE_DEFAULT))
        val open = PendingIntent.getActivity(applicationContext, 2, Intent(applicationContext, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val notification = NotificationCompat.Builder(applicationContext, CHANNEL)
            .setSmallIcon(R.drawable.ic_launcher_foreground)
            .setContentTitle("⏳ ${formatHours(hours)} fast done!")
            .setContentText(window?.let { "Your eating window is open until $it. End the fast in the app when you eat." }
                ?: "Goal reached. End the fast in the app when you break it.")
            .setContentIntent(open)
            .setAutoCancel(true)
            .build()
        NotificationManagerCompat.from(applicationContext).notify(ID, notification)
        return Result.success()
    }

    companion object {
        private const val NAME = "fast-goal"
        private const val CHANNEL = "fasting"
        private const val ID = 40
        private const val KEY_HOURS = "hours"
        private const val KEY_WINDOW = "window"

        /** Schedules the "goal reached" notification for [fast], or cancels it when nothing is running */
        fun schedule(context: Context, fast: FastInfo?, windowCloses: String? = null) {
            val work = WorkManager.getInstance(context)
            if (fast == null || !fast.active) {
                work.cancelUniqueWork(NAME)
                return
            }
            val delay = Duration.between(Instant.now(), fast.goal).toMillis()
            if (delay <= 0) {
                work.cancelUniqueWork(NAME)
                return
            }
            val request = OneTimeWorkRequestBuilder<FastGoalWorker>()
                .setInitialDelay(delay, TimeUnit.MILLISECONDS)
                .setInputData(workDataOf(KEY_HOURS to fast.goalHours, KEY_WINDOW to windowCloses))
                .build()
            work.enqueueUniqueWork(NAME, ExistingWorkPolicy.REPLACE, request)
        }
    }
}

/** 16 → "16h", 16.5 → "16h 30m" */
fun formatHours(hours: Double): String {
    val minutes = Math.round(hours * 60)
    return if (minutes % 60 == 0L) "${minutes / 60}h" else "${minutes / 60}h ${minutes % 60}m"
}
