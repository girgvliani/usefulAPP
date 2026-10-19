package com.liferpg.sync

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import com.github.takahirom.roborazzi.captureRoboImage
import com.liferpg.sync.ui.FastingContent
import com.liferpg.sync.ui.LifeRpgTheme
import com.liferpg.sync.ui.Rpg
import com.liferpg.sync.ui.clock
import com.liferpg.sync.ui.stageAt
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.time.Instant
import java.time.OffsetDateTime

/** Fasting from real server responses (test resources): a 16:8 running, and the start screen. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [36], qualifiers = "w393dp-h2600dp-xxhdpi")
class FastingScreenshotTest {
    private fun load(name: String) = parseFastsOverview(JSONObject(javaClass.getResource("/$name")!!.readText()))
    private val running = load("fasts_active.json")
    private val idle = load("fasts_idle.json")
    // The moment the response was made, so the timer shows what it showed then
    private val then = OffsetDateTime.parse(running.active!!.startedAt).toInstant().plusSeconds((running.active!!.hours * 3600).toLong())

    @Test
    fun parsesTheServerResponse() {
        val fast = running.active!!
        assertEquals("intermittent", fast.kind)
        assertEquals(16.0, fast.goalHours, 0.0)
        assertTrue(fast.windowOpens != null && fast.windowCloses != null)
        assertNull(idle.active)
        assertEquals(5, idle.history.size)
        assertEquals(4, idle.completed)  // the 12h of a 16h goal was ended early
        assertEquals(listOf("14:10", "16:8", "18:6", "20:4", "OMAD"), idle.presets["intermittent"]!!.map { it.name })
        assertEquals(13.33, fast.hoursAt(then), 0.02)
    }

    @Test
    fun stagesAndClock() {
        assertEquals("Fat burning rising", stageAt(13.0, running.stages).first)
        assertEquals("Next: Ketosis starting at 16h", stageAt(13.0, running.stages).third)
        assertEquals("Long fast", stageAt(80.0, running.stages).first)
        assertEquals("13:20:00", clock(13 + 1 / 3.0))
        assertEquals("16h 30m", formatHours(16.5))
    }

    @Test
    fun runningFast() = capture("fasting_running") { FastingContent(running, now = then) }

    @Test
    fun startScreen() = capture("fasting_start") { FastingContent(idle, now = Instant.now()) }

    private fun capture(name: String, content: @Composable () -> Unit) {
        captureRoboImage("build/screenshots/$name.png") {
            LifeRpgTheme { Box(Modifier.fillMaxSize().background(Rpg.Background)) { content() } }
        }
    }
}
