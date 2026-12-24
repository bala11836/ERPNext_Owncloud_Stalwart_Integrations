package com.example.erp.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** The map's own rules that need no map engine: which layers show, and that a corner changes on the flat view only. */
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
}
