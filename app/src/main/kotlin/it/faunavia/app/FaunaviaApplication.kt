package it.faunavia.app

import android.app.Application
import androidx.work.WorkManager
import it.faunavia.domain.AppClock
import it.faunavia.local.LocalRepositories
import it.faunavia.occurrence.GbifOccurrenceProvider
import it.faunavia.occurrence.NnbOccurrenceProvider
import it.faunavia.occurrence.OccurrenceGateway
import it.faunavia.occurrence.UrlConnectionOccurrenceHttpClient
import it.faunavia.route.RouteImportService
import it.faunavia.exploration.ExplorationService
import it.faunavia.exploration.NominatimPlaceSearch
import it.faunavia.exploration.PlaceSearch
import it.faunavia.exploration.UrlConnectionPlaceHttpClient
import it.faunavia.exploration.OsrmTripRouting
import it.faunavia.exploration.UrlConnectionRoutingHttpClient
import it.faunavia.taxonomy.CatalogueTaxonSelectionStore
import it.faunavia.taxonomy.GbifTaxonomyProvider
import it.faunavia.taxonomy.TaxonomySearch
import it.faunavia.taxonomy.TaxonomySearchService
import it.faunavia.taxonomy.UrlConnectionGbifHttpClient
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

class FaunaviaApplication : Application() {
    private val clock = object : AppClock {
        override fun nowEpochMillis(): Long = System.currentTimeMillis()
    }

    val repositories by lazy {
        LocalRepositories.open(this, clock)
    }
    internal val privatePhotos by lazy { PrivatePhotoStore(this) }
    internal val fieldEncounters by lazy { FieldEncounterStore(this) }
    internal val privateVideos by lazy { PrivateVideoStore(this, privatePhotos) }
    internal val memoryVideos by lazy { MemoryVideos(privateVideos, repositories.videos, privatePhotos) }
    internal val localBackup by lazy { LocalBackupArchive(this, repositories.backup, privatePhotos, videos = privateVideos) }
    internal suspend fun restoreBackup(prepared: PreparedBackup): BackupPreview =
        kotlinx.coroutines.withContext(kotlinx.coroutines.NonCancellable) {
            val report = reminderPreferences.withBackup { localBackup.restore(prepared) }
            runCatching { fieldEncounters.cleanAudio() }
            summaryNotifications.cancel()
            val scheduled = runCatching { reminderPreferences.reconcile(force = true) }.isSuccess
            localBackup.lastMessage = listOfNotNull("Ripristino completato: ${report.summary}.",
                report.legacyWarning,
                if (scheduled) null else "Controlla il riepilogo giornaliero nelle impostazioni: la pianificazione va riprovata.",
                localBackup.cleanupWarning).joinToString(" ")
            report
        }
    internal val summaryNotifications by lazy { DailySummaryNotifications(this) }
    internal val reminderPreferences by lazy {
        ReminderPreferences(repositories.settings, ReminderScheduler(WorkManager.getInstance(this)), summaryNotifications)
    }
    internal val reminderRunner by lazy {
        ReminderRunner(repositories.dailyReminder, clock, { java.time.ZoneId.systemDefault() },
            summaryNotifications::allowed, summaryNotifications::post)
    }

    private lateinit var startupRecovery: Job

    internal suspend fun awaitStartupRecovery() = startupRecovery.join()

    override fun onCreate() {
        super.onCreate()
        startupRecovery = CoroutineScope(SupervisorJob() + Dispatchers.IO).launch {
            runCatching { fieldEncounters.cleanAudio() }
            try { reminderPreferences.reconcile() }
            catch (failure: Exception) { reminderRecoveryWarning(failure, "Cannot restore reminder; next app opening retries.") }
        }
    }

    val speciesMetadata: it.faunavia.exploration.SpeciesMetadataLookup by lazy {
        it.faunavia.exploration.RemoteSpeciesMetadata(it.faunavia.exploration.UrlConnectionSpeciesMetadataHttp(),
            SharedPreferencesSpeciesMetadataCache(this), clock)
    }
    internal val speciesImageLoader: SpeciesMapImageLoader by lazy { CommonsMapImageLoader(this) }
    internal val speciesProfiles by lazy {
        it.faunavia.exploration.SpeciesProfileService(repositories.catalogue, SpeciesProfileCachePreferences(this))
    }

    val taxonomySearch: TaxonomySearch by lazy {
        TaxonomySearchService(
            store = CatalogueTaxonSelectionStore(repositories.catalogue),
            provider = GbifTaxonomyProvider(UrlConnectionGbifHttpClient(), clock),
            clock = clock,
        )
    }

    val routeImportService by lazy {
        RouteImportService(clock, repositories.routes)
    }

    /** F6 composes the gateway here; F8 will render its explicit cache and failure states. */
    val occurrenceGateway by lazy {
        val http = UrlConnectionOccurrenceHttpClient()
        OccurrenceGateway(
            cache = repositories.occurrenceCache,
            providers = listOf(
                GbifOccurrenceProvider(http, clock),
                NnbOccurrenceProvider(http, clock),
            ),
            clock = clock,
        )
    }

    val explorationService by lazy { ExplorationService(occurrenceGateway) }
    val tripRouting by lazy { OsrmTripRouting(UrlConnectionRoutingHttpClient()) }

    val placeSearch: PlaceSearch by lazy {
        NominatimPlaceSearch(UrlConnectionPlaceHttpClient(), PlaceCachePreferences(this))
    }
}
