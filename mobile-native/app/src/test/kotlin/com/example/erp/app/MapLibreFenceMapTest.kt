package com.example.erp.app

import com.example.erp.core.Palettes
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** The map's own rules that need no map engine: which layers show, and that a corner changes on the flat view only. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class MapLibreFenceMapTest {
    @Test
    fun aTouchOnATiltedMapTurnsItFlatAndChangesNoCorner() {
        val done = mutableListOf<String>()
        for (tilt in listOf(0.0, 0.5, 1.0, 20.0, 45.0, 60.0)) MapLibreFenceMap.onFlat(tilt, { done += "flat first at $tilt" }) { done += "corner at $tilt" }
        assertEquals(listOf("corner at 0.0", "corner at 0.5", "flat first at 1.0", "flat first at 20.0", "flat first at 45.0", "flat first at 60.0"), done)
    }

    @Test
    fun buildingsArePlainOutlinesOnTheFlatMapAndBlocksOnlyWhenTilted() {
        fun on(photo: Boolean, flat: Boolean) = MapLibreFenceMap.layersOn(photo, flat).filterValues { it }.keys
        for (flat in listOf(true, false)) assertEquals("the photo alone", setOf("site"), on(photo = true, flat = flat))
        assertTrue(on(photo = false, flat = true).containsAll(listOf("ground", "road", "block-edge", "outlines")))
        assertFalse("no roof leans over the ground on the flat map", "blocks" in on(photo = false, flat = true))
        assertTrue("blocks" in on(photo = false, flat = false))
        assertFalse("outlines" in on(photo = false, flat = false))
        for (flat in listOf(true, false)) assertFalse("site" in on(photo = false, flat = flat))
    }

    /** What is drawn comes after the blocks (so over them when tilted, seen on an emulator) and is never switched off. */
    @Test
    fun theFenceIsDrawnOverTheBlocksAndNeverSwitchedOff() {
        val fence = listOf("band", "band-casing", "band-edge", "area", "casing", "line", "line-wrong", "picked", "corner")
        for (look in Palettes.all) {
            val style = MapLibreFenceMap.styleJson(java.io.File("site.pmtiles"), look)
            // The engine refuses a filter that mixes the older "$type" form with expressions, and draws the layer nowhere: the fence's
            // own line, its problem line and the ring of a picked corner were missing on phones.
            assertFalse(look.name, "\$type" in style)
            val order = JSONObject(style).getJSONArray("layers").let { all -> (0 until all.length()).map { all.getJSONObject(it).getString("id") } }
            for (id in fence) assertTrue("${look.name}: $id", order.indexOf(id) > order.indexOf("blocks"))
        }
        for (photo in listOf(true, false)) for (flat in listOf(true, false)) assertTrue(MapLibreFenceMap.layersOn(photo, flat).keys.none { it in fence })
    }
}
