import android.app.Activity;
import androidx.credentials.Credential;
import androidx.credentials.CredentialManager;
import androidx.credentials.CustomCredential;
import androidx.credentials.exceptions.GetCredentialCancellationException;
import com.google.android.gms.games.PlayGames;
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential;
import com.google.firebase.crashlytics.FirebaseCrashlytics;
import java.util.ArrayList;
import java.util.List;
import org.godotengine.godotfirebase.FirebaseAuthBridge;
import org.godotengine.godotfirebase.FirebaseCrashlyticsBridge;

public final class BridgeBehavior {
    private record Auth(long id, String provider, String token, int code, String message) {}
    private record Crashlytics(long id, int code, String message, boolean hasValue, boolean value) {}

    private static final List<Auth> AUTH = new ArrayList<>();
    private static final List<Crashlytics> CRASHLYTICS = new ArrayList<>();

    public static void auth(long id, String provider, String token, int code, String message) {
        AUTH.add(new Auth(id, provider, token, code, message));
    }

    public static void crashlytics(long id, int code, String message, boolean hasValue, boolean value) {
        CRASHLYTICS.add(new Crashlytics(id, code, message, hasValue, value));
    }

    private static void require(boolean accepted, String message) {
        if (!accepted) throw new AssertionError(message);
    }

    private static void expectAuth(Auth expected) {
        require(AUTH.equals(List.of(expected)), "Auth expected " + expected + ", got " + AUTH);
        AUTH.clear();
    }

    private static void expectCrashlytics(Crashlytics expected) {
        require(CRASHLYTICS.equals(List.of(expected)), "Crashlytics expected " + expected + ", got " + CRASHLYTICS);
        CRASHLYTICS.clear();
    }

    private static void testAuth() {
        Activity activity = new Activity();
        FirebaseAuthBridge.request(activity, "google", "", 1);
        expectAuth(new Auth(1, "google", "", -1, "firebase/auth/google_web_client_id is required"));

        FirebaseAuthBridge.request(activity, "google", "synthetic-client", 2);
        require(AUTH.isEmpty(), "Google must wait for the credential callback");
        require("synthetic-client".equals(CredentialManager.clientId), "Google received the wrong client ID");
        CredentialManager.result(new CustomCredential(GoogleIdTokenCredential.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL, "synthetic-token"));
        expectAuth(new Auth(2, "google", "synthetic-token", 0, ""));

        FirebaseAuthBridge.request(activity, "google", "synthetic-client", 3);
        CredentialManager.error(new GetCredentialCancellationException("private SDK details"));
        expectAuth(new Auth(3, "google", "", -5, "provider sign-in was cancelled"));

        FirebaseAuthBridge.request(activity, "google", "synthetic-client", 4);
        CredentialManager.result(new Credential("wrong-type", ""));
        expectAuth(new Auth(4, "google", "", -2, "unexpected Google credential type"));

        FirebaseAuthBridge.request(activity, "google", "synthetic-client", 5);
        FirebaseAuthBridge.clearState(activity);
        require(CredentialManager.cancelled && CredentialManager.cleared, "Clearing must cancel pending provider work");
        require(AUTH.isEmpty(), "Synchronous cancellation produced a callback");
        CredentialManager.result(new CustomCredential(GoogleIdTokenCredential.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL, "late-token"));
        require(AUTH.isEmpty(), "Late provider callback escaped cancellation");

        FirebaseAuthBridge.request(activity, "play_games_platform", "synthetic-client", 6);
        expectAuth(new Auth(6, "play_games_platform", "", -1, "Play Games application ID is missing from the export"));
        activity.metadata.putString("com.google.android.gms.games.APP_ID", "synthetic-game");
        FirebaseAuthBridge.request(activity, "play_games_platform", "synthetic-client", 7);
        PlayGames.CLIENT.authenticated.succeed(new PlayGames.Authentication(false));
        PlayGames.CLIENT.signIn.succeed(new PlayGames.Authentication(true));
        require(AUTH.isEmpty(), "Play Games must wait for the server authorization code");
        require("synthetic-client".equals(PlayGames.CLIENT.clientId), "Play Games received the wrong client ID");
        PlayGames.CLIENT.code.succeed("synthetic-code");
        expectAuth(new Auth(7, "play_games_platform", "synthetic-code", 0, ""));
    }

    private static void testCrashlytics() {
        FirebaseCrashlytics sdk = FirebaseCrashlytics.INSTANCE;
        sdk.unavailable = true;
        require(!FirebaseCrashlyticsBridge.initialize(), "Unavailable Crashlytics initialized");
        sdk.unavailable = false;
        require(FirebaseCrashlyticsBridge.initialize(), "Available Crashlytics did not initialize");

        FirebaseCrashlyticsBridge.setCustomKeys(
                new String[]{"text", "bool", "long", "decimal"}, new String[]{"ç🚀", null, null, null},
                new byte[]{0, 1, 2, 3}, new long[]{0, 1, Long.MAX_VALUE, 0},
                new double[]{0, 0, 0, 1.25}, 8);
        require(sdk.keys.get("text").equals("ç🚀"), "Text key changed");
        require(sdk.keys.get("bool").equals(true), "Boolean overload was not used");
        require(sdk.keys.get("long").equals(Long.MAX_VALUE), "Long key lost precision");
        require(sdk.keys.get("decimal").equals(1.25), "Double overload was not used");
        expectCrashlytics(new Crashlytics(8, 0, "", false, false));

        FirebaseCrashlyticsBridge.recordError("Fixture", "message", new String[]{"_ready"},
                new String[]{"res://fixture.gd"}, new int[]{42}, 9);
        require(sdk.error.getMessage().equals("Fixture: message"), "Error name or message changed");
        require(List.of(sdk.error.getStackTrace()).equals(List.of(
                new StackTraceElement("GDScript", "_ready", "res://fixture.gd", 42))), "Wrong GDScript stack");
        expectCrashlytics(new Crashlytics(9, 0, "", false, false));

        FirebaseCrashlyticsBridge.recordError("Fixture", "empty", new String[0], new String[0], new int[0], 10);
        require(sdk.error.getStackTrace().length == 0, "Bridge synthesized stack frames");
        expectCrashlytics(new Crashlytics(10, 0, "", false, false));

        FirebaseCrashlyticsBridge.setCollectionEnabled(true, 11);
        expectCrashlytics(new Crashlytics(11, 0, "", false, false));
        FirebaseCrashlyticsBridge.request("check_unsent_reports", 12);
        expectCrashlytics(new Crashlytics(12, 0, "", true, false));
        require(sdk.reportChecks == 0, "SDK check ran during automatic collection");

        FirebaseCrashlyticsBridge.setCollectionEnabled(false, 13);
        expectCrashlytics(new Crashlytics(13, 0, "", false, false));
        FirebaseCrashlyticsBridge.request("check_unsent_reports", 14);
        require(CRASHLYTICS.isEmpty(), "Report callback returned before SDK completion");
        sdk.reportCheck.succeed(true);
        expectCrashlytics(new Crashlytics(14, 0, "", true, true));
        FirebaseCrashlyticsBridge.request("check_unsent_reports", 15);
        sdk.reportCheck.fail(new IllegalStateException("private SDK details"));
        expectCrashlytics(new Crashlytics(15, -3, "Crashlytics report check failed", false, false));
    }

    public static void main(String[] args) {
        System.load(args[0]);
        testAuth();
        testCrashlytics();
        System.out.println("Android Java bridge behavior: OK");
    }
}
