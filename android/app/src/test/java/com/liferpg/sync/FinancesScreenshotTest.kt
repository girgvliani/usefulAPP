package com.liferpg.sync

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.ui.Modifier
import com.github.takahirom.roborazzi.captureRoboImage
import com.liferpg.sync.ui.FinancesContent
import com.liferpg.sync.ui.LifeRpgTheme
import com.liferpg.sync.ui.Rpg
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** Manage finances from a real server response (test resources/finances.json). */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [36], qualifiers = "w393dp-h3000dp-xxhdpi")
class FinancesScreenshotTest {
    private val finances = parseFinances(JSONObject(javaClass.getResource("/finances.json")!!.readText()))

    @Test
    fun parsesTheServerResponse() {
        assertEquals("GEL", finances.currency)
        assertEquals(listOf("GEL", "USD"), finances.monthly.keys.toList())  // your own currency first
        assertEquals("Rent", finances.subscriptions.first().name)  // overdue, so first
        assertEquals("overdue", finances.subscriptions.first().status)
        assertEquals(50.0, finances.subscriptions.first { it.name == "Gym" }.monthly, 0.001)
        assertEquals(4, finances.cycles.size)
    }

    @Test
    fun texts() {
        assertEquals("15.99 USD", money(15.99, "USD"))
        assertEquals("1,200 GEL", money(1200.0, "GEL"))
        assertEquals("tomorrow", whenText(1))
        assertEquals("2 days overdue", whenText(-2))
    }

    @Test
    fun screen() {
        captureRoboImage("build/screenshots/finances.png") {
            LifeRpgTheme { Box(Modifier.fillMaxSize().background(Rpg.Background)) { FinancesContent(finances) } }
        }
    }
}
