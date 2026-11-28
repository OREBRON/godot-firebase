"""Minimal compile-time API and stateful SDK doubles for the host-JVM bridge tests."""

SOURCES = {
    "android.app.Activity": """import android.content.pm.PackageManager;
import android.os.Bundle;
public class Activity {
    public final Bundle metadata = new Bundle();
    public void runOnUiThread(Runnable action) { action.run(); }
    public boolean isFinishing() { return false; }
    public boolean isDestroyed() { return false; }
    public PackageManager getPackageManager() { return new PackageManager(metadata); }
    public String getPackageName() { return "fixture.app"; }
}""",
    "android.content.pm.PackageManager": """import android.os.Bundle;
public class PackageManager {
    public static final int GET_META_DATA = 128;
    private final Bundle metadata;
    public PackageManager(Bundle metadata) { this.metadata = metadata; }
    public ApplicationInfo getApplicationInfo(String name, int flags) throws NameNotFoundException {
        return new ApplicationInfo(metadata);
    }
    public static class ApplicationInfo {
        public final Bundle metaData;
        ApplicationInfo(Bundle metadata) { metaData = metadata; }
    }
    public static class NameNotFoundException extends Exception {}
}""",
    "android.os.Bundle": """public class Bundle {
    private final java.util.Map<String, String> strings = new java.util.HashMap<>();
    public void putString(String key, String value) { strings.put(key, value); }
    public String getString(String key) { return strings.get(key); }
    public boolean containsKey(String key) { return strings.containsKey(key); }
}""",
    "android.os.CancellationSignal": """public class CancellationSignal {
    private boolean cancelled;
    private OnCancelListener listener;
    public interface OnCancelListener { void onCancel(); }
    public void setOnCancelListener(OnCancelListener callback) { listener = callback; }
    public void cancel() {
        cancelled = true;
        if (listener != null) listener.onCancel();
    }
    public boolean isCanceled() { return cancelled; }
}""",
    "androidx.credentials.ClearCredentialStateRequest": "public class ClearCredentialStateRequest {}",
    "androidx.credentials.Credential": """import android.os.Bundle;
public class Credential {
    private final String type;
    private final Bundle data = new Bundle();
    public Credential(String type, String token) { this.type = type; data.putString("idToken", token); }
    public String getType() { return type; }
    public Bundle getData() { return data; }
}""",
    "androidx.credentials.CustomCredential": """public class CustomCredential extends Credential {
    public CustomCredential(String type, String data) { super(type, data); }
}""",
    "androidx.credentials.CredentialManagerCallback": """public interface CredentialManagerCallback<R, E> {
    void onResult(R result);
    void onError(E error);
}""",
    "androidx.credentials.CredentialManager": """import android.app.Activity;
import android.os.CancellationSignal;
import androidx.credentials.exceptions.ClearCredentialException;
import androidx.credentials.exceptions.GetCredentialException;
import androidx.credentials.exceptions.GetCredentialCancellationException;
import java.util.concurrent.Executor;

public class CredentialManager {
    private static CredentialManagerCallback<GetCredentialResponse, GetCredentialException> callback;
    private static CancellationSignal signal;
    public static String clientId;
    public static boolean cleared, cancelled;

    public static CredentialManager create(Activity activity) { return new CredentialManager(); }
    public void getCredentialAsync(Activity activity, GetCredentialRequest request,
            CancellationSignal cancellation, Executor executor,
            CredentialManagerCallback<GetCredentialResponse, GetCredentialException> newCallback) {
        clientId = request.clientId();
        signal = cancellation;
        callback = newCallback;
        signal.setOnCancelListener(() -> newCallback.onError(new GetCredentialCancellationException("cleared")));
    }
    public void clearCredentialStateAsync(ClearCredentialStateRequest request, CancellationSignal cancellation,
            Executor executor, CredentialManagerCallback<Void, ClearCredentialException> completion) {
        cancelled = signal.isCanceled();
        cleared = true;
        completion.onResult(null);
    }
    public static void result(Credential credential) { callback.onResult(new GetCredentialResponse(credential)); }
    public static void error(GetCredentialException error) { callback.onError(error); }
}""",
    "androidx.credentials.GetCredentialRequest": """import com.google.android.libraries.identity.googleid.GetSignInWithGoogleOption;
public record GetCredentialRequest(String clientId) {
    public static class Builder {
        private String clientId;
        public Builder addCredentialOption(GetSignInWithGoogleOption option) { clientId = option.clientId(); return this; }
        public GetCredentialRequest build() { return new GetCredentialRequest(clientId); }
    }
}""",
    "androidx.credentials.GetCredentialResponse": """public record GetCredentialResponse(Credential credential) {
    public Credential getCredential() { return credential; }
}""",
    "androidx.credentials.exceptions.ClearCredentialException": "public class ClearCredentialException extends Exception {}",
    "androidx.credentials.exceptions.GetCredentialException": """public class GetCredentialException extends Exception {
    public GetCredentialException(String message) { super(message); }
}""",
    "androidx.credentials.exceptions.GetCredentialCancellationException": """public class GetCredentialCancellationException extends GetCredentialException {
    public GetCredentialCancellationException(String message) { super(message); }
}""",
    "com.google.android.libraries.identity.googleid.GetSignInWithGoogleOption": """public record GetSignInWithGoogleOption(String clientId) {
    public record Builder(String clientId) {
        public GetSignInWithGoogleOption build() { return new GetSignInWithGoogleOption(clientId); }
    }
}""",
    "com.google.android.libraries.identity.googleid.GoogleIdTokenCredential": """import android.os.Bundle;
public record GoogleIdTokenCredential(String token) {
    public static final String TYPE_GOOGLE_ID_TOKEN_CREDENTIAL = "google-id-token";
    public static GoogleIdTokenCredential createFrom(Bundle data) { return new GoogleIdTokenCredential(data.getString("idToken")); }
    public String getIdToken() { return token; }
}""",
    "com.google.android.gms.common.api.ApiException": """public class ApiException extends Exception {
    public int getStatusCode() { throw new UnsupportedOperationException(); }
}""",
    "com.google.android.gms.common.api.CommonStatusCodes": """public class CommonStatusCodes { public static final int CANCELED = 16; }""",
    "com.google.android.gms.tasks.Task": """import java.util.function.Consumer;
public class Task<T> {
    private Consumer<Task<T>> listener;
    private T result;
    private Exception error;
    public void addOnCompleteListener(Consumer<Task<T>> callback) { listener = callback; }
    public boolean isSuccessful() { return error == null; }
    public T getResult() { return result; }
    public Exception getException() { return error; }
    public void succeed(T value) { result = value; listener.accept(this); }
    public void fail(Exception failure) { error = failure; listener.accept(this); }
}""",
    "com.google.android.gms.games.PlayGames": """import android.app.Activity;
import com.google.android.gms.tasks.Task;
public class PlayGames {
    public static final Client CLIENT = new Client();
    public static Client getGamesSignInClient(Activity activity) { return CLIENT; }
    public record Authentication(boolean isAuthenticated) {}
    public static class Client {
        public final Task<Authentication> authenticated = new Task<>();
        public final Task<Authentication> signIn = new Task<>();
        public final Task<String> code = new Task<>();
        public String clientId;
        public Task<Authentication> isAuthenticated() { return authenticated; }
        public Task<Authentication> signIn() { return signIn; }
        public Task<String> requestServerSideAccess(String id, boolean refresh) { clientId = id; return code; }
    }
}""",
    "com.google.android.gms.games.PlayGamesSdk": """public class PlayGamesSdk {
    public static void initialize(android.app.Activity activity) {}
}""",
    "com.google.firebase.crashlytics.FirebaseCrashlytics": """import com.google.android.gms.tasks.Task;
import java.util.HashMap;
import java.util.Map;
public class FirebaseCrashlytics {
    public static final FirebaseCrashlytics INSTANCE = new FirebaseCrashlytics();
    public final Map<String, Object> keys = new HashMap<>();
    public boolean unavailable;
    public int reportChecks;
    public Task<Boolean> reportCheck;
    public Throwable error;
    private boolean collectionEnabled;
    public static FirebaseCrashlytics getInstance() {
        if (INSTANCE.unavailable) throw new IllegalStateException("Crashlytics unavailable");
        return INSTANCE;
    }
    public void log(String text) {}
    public void setUserId(String userId) {}
    public void setCrashlyticsCollectionEnabled(boolean enabled) { collectionEnabled = enabled; }
    public boolean isCrashlyticsCollectionEnabled() { return collectionEnabled; }
    public boolean didCrashOnPreviousExecution() { return false; }
    public void setCustomKey(String key, String text) { keys.put(key, text); }
    public void setCustomKey(String key, boolean value) { keys.put(key, value); }
    public void setCustomKey(String key, long value) { keys.put(key, value); }
    public void setCustomKey(String key, double value) { keys.put(key, value); }
    public void recordException(Throwable failure) { error = failure; }
    public Task<Boolean> checkForUnsentReports() {
        reportChecks++;
        reportCheck = new Task<>();
        return reportCheck;
    }
    public void sendUnsentReports() {}
    public void deleteUnsentReports() {}
}""",
}
