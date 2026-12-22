// SPDX-License-Identifier: GPL-3.0-or-later
package dev.viagarawallpapers.wallpaper

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class WallpaperRepositoryMultiRepoTest {

    @Test
    fun `remote sources include both Wallpapers- overflow and wallpapers-foss repositories`() {
        val urls = WallpaperRepository.REMOTE_SOURCES.map { it.catalogUrl }
        assertTrue(urls.any { it.contains("S-Marcos-S/Wallpapers-/main/wallpapers/catalog.json") })
        assertTrue(urls.any { it.contains("S-Marcos-S/wallpapers-foss/main/wallpapers/catalog.json") })
        assertTrue(WallpaperRepository.REMOTE_SOURCES.first().catalogUrl.contains("S-Marcos-S/Wallpapers-"))
    }

    @Test
    fun `mergeCatalogs preserves order, deduplicates IDs, and selects newest notification`() {
        val overflowCatalog = WallpaperCatalog(
            categories = listOf(WallpaperCategory("all", "Todos"), WallpaperCategory("minimal", "Minimalista")),
            wallpapers = listOf(
                WallpaperItem(
                    id = "new_1",
                    name = "Aurora Minimal",
                    author = "Author",
                    thumbnailUrl = "https://raw.githubusercontent.com/S-Marcos-S/Wallpapers-/main/wallpapers/thumbnails/new_1.webp",
                    fullUrl = "https://raw.githubusercontent.com/S-Marcos-S/Wallpapers-/main/wallpapers/full/new_1.jpg",
                ),
            ),
            latestNotification = WallpaperNotificationInfo(
                id = "notif_200",
                title = "New Pack",
                message = "Added to overflow repo",
                timestamp = 2000L,
            ),
        )
        val primaryCatalog = WallpaperCatalog(
            categories = listOf(WallpaperCategory("all", "Todos"), WallpaperCategory("anime", "Anime")),
            wallpapers = listOf(
                WallpaperItem(
                    id = "old_1",
                    name = "Classic Foss",
                    author = "Author",
                    thumbnailUrl = "https://raw.githubusercontent.com/S-Marcos-S/wallpapers-foss/main/wallpapers/thumbnails/old_1.webp",
                    fullUrl = "https://raw.githubusercontent.com/S-Marcos-S/wallpapers-foss/main/wallpapers/full/old_1.jpg",
                ),
            ),
            latestNotification = WallpaperNotificationInfo(
                id = "notif_100",
                title = "Old Pack",
                message = "Older notification",
                timestamp = 1000L,
            ),
        )

        val merged = WallpaperRepository.mergeCatalogs(listOf(overflowCatalog, primaryCatalog))
        assertEquals(listOf("new_1", "old_1"), merged.wallpapers.map { it.id })
        assertEquals(listOf("all", "favorites", "minimal", "anime"), merged.categories.map { it.id })
        assertNotNull(merged.latestNotification)
        assertEquals("notif_200", merged.latestNotification?.id)
    }

    @Test
    fun `isValidCatalogJson rejects non-catalog payloads`() {
        assertTrue(WallpaperRepository.isValidCatalogJson("""{"version":1,"wallpapers":[]}"""))
        assertFalse(WallpaperRepository.isValidCatalogJson("<html>404</html>"))
    }
}
