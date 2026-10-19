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
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import org.json.JSONObject
import java.util.concurrent.TimeUnit

// ---- Manage finances: subscriptions and recurring bills

/** status: overdue / today / soon (within a week) / later / paused */
data class Subscription(
    val id: Int,
    val name: String,
    val amount: Double,
    val currency: String,
    val cycle: String,
    val cycleLabel: String,
    val nextDue: String,
    val daysUntil: Int,
    val status: String,
    val category: String?,
    val note: String?,
    val autopay: Boolean,
    val active: Boolean,
    val remindDays: Int,
    val lastPaid: String?,
    val monthly: Double,
    val yearly: Double,
)

data class UpcomingCharge(val id: Int, val name: String, val amount: Double, val currency: String, val date: String, val daysUntil: Int)

data class Finances(
    val currency: String,
    val subscriptions: List<Subscription>,
    val upcoming: List<UpcomingCharge>,
    val active: Int,
    val monthly: Map<String, Double>,
    val yearly: Map<String, Double>,
    val next30: Map<String, Double>,
    val byCategory: List<Pair<String, Map<String, Double>>>,
    val cycles: List<Pair<String, String>>,
    val categories: List<String>,
)

private fun JSONObject.amounts(): Map<String, Double> = keys().asSequence().associateWith { getDouble(it) }

private fun JSONObject.optStr(key: String): String? = if (isNull(key)) null else getString(key)

fun parseFinances(j: JSONObject): Finances {
    val subs = j.getJSONArray("subscriptions")
    val upcoming = j.getJSONArray("upcoming")
    val totals = j.getJSONObject("totals")
    val byCategory = totals.getJSONArray("by_category")
    val cycles = j.getJSONObject("cycles")
    val categories = j.getJSONArray("categories")
    return Finances(
        currency = j.getString("currency"),
        subscriptions = (0 until subs.length()).map { i ->
            subs.getJSONObject(i).let { s ->
                Subscription(
                    s.getInt("id"), s.getString("name"), s.getDouble("amount"), s.getString("currency"), s.getString("cycle"),
                    s.getString("cycle_label"), s.getString("next_due"), s.getInt("days_until"), s.getString("status"),
                    s.optStr("category"), s.optStr("note"), s.getBoolean("autopay"), s.getBoolean("active"), s.getInt("remind_days"),
                    s.optStr("last_paid"), s.getDouble("monthly"), s.getDouble("yearly"),
                )
            }
        },
        upcoming = (0 until upcoming.length()).map { i ->
            upcoming.getJSONObject(i).let { u -> UpcomingCharge(u.getInt("id"), u.getString("name"), u.getDouble("amount"), u.getString("currency"), u.getString("date"), u.getInt("days_until")) }
        },
        active = totals.getInt("active"),
        monthly = totals.getJSONObject("monthly").amounts(),
        yearly = totals.getJSONObject("yearly").amounts(),
        next30 = totals.getJSONObject("next_30_days").amounts(),
        byCategory = (0 until byCategory.length()).map { i -> byCategory.getJSONObject(i).let { it.getString("category") to it.getJSONObject("monthly").amounts() } },
        cycles = cycles.keys().asSequence().map { it to cycles.getString(it) }.toList(),
        categories = (0 until categories.length()).map { categories.getString(it) },
    )
}

/** 15.99 → "15.99", 600.0 → "600" */
fun money(amount: Double, currency: String): String =
    (if (amount % 1.0 == 0.0) "%,.0f".format(amount) else "%,.2f".format(amount)) + " $currency"

/**
 * Once a day (morning): a notification for each subscription or bill due within its reminder window,
 * e.g. "Netflix · 15.99 USD tomorrow". Manual bills that are overdue get one too.
 */
class BillReminderWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {

    override suspend fun doWork(): Result {
        val settings = Settings(applicationContext)
        if (!settings.isConfigured) return Result.success()
        val finances = try {
            Api(settings).finances()
        } catch (e: Exception) {
            return Result.retry()
        }
        val due = finances.subscriptions.filter { s ->
            s.active && (s.daysUntil in 0..s.remindDays || (s.daysUntil < 0 && !s.autopay))
        }
        if (due.isEmpty()) return Result.success()
        val allowed = Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
            ContextCompat.checkSelfPermission(applicationContext, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
        if (!allowed) return Result.success()
        applicationContext.getSystemService(NotificationManager::class.java)
            .createNotificationChannel(NotificationChannel(CHANNEL, "Bills and subscriptions", NotificationManager.IMPORTANCE_DEFAULT))
        val open = PendingIntent.getActivity(applicationContext, 3, Intent(applicationContext, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val lines = due.map { "${it.name} · ${money(it.amount, it.currency)} ${whenText(it.daysUntil)}" }
        val notification = NotificationCompat.Builder(applicationContext, CHANNEL)
            .setSmallIcon(R.drawable.ic_launcher_foreground)
            .setContentTitle(if (due.size == 1) "💳 ${lines.first()}" else "💳 ${due.size} payments coming up")
            .setContentText(lines.joinToString(", "))
            .setStyle(NotificationCompat.BigTextStyle().bigText(lines.joinToString("\n")))
            .setContentIntent(open)
            .setAutoCancel(true)
            .build()
        NotificationManagerCompat.from(applicationContext).notify(ID, notification)
        return Result.success()
    }

    companion object {
        private const val CHANNEL = "bills"
        private const val ID = 50
        private const val HOUR = 9

        fun schedule(context: Context) {
            val request = PeriodicWorkRequestBuilder<BillReminderWorker>(1, TimeUnit.DAYS)
                .setInitialDelay(TipWorker.delayUntil(HOUR), TimeUnit.MILLISECONDS)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork("bill-reminders", ExistingPeriodicWorkPolicy.KEEP, request)
        }
    }
}

/** 0 → "today", 1 → "tomorrow", 5 → "in 5 days", -2 → "2 days overdue" */
fun whenText(days: Int): String = when {
    days < -1 -> "${-days} days overdue"
    days == -1 -> "1 day overdue"
    days == 0 -> "today"
    days == 1 -> "tomorrow"
    else -> "in $days days"
}
