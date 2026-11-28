package org.godotengine.godotfirebase;

import com.google.firebase.crashlytics.FirebaseCrashlytics;

/** Crashlytics annotations on the already configured default FirebaseApp. */
public final class FirebaseCrashlyticsBridge {
    private FirebaseCrashlyticsBridge() {}

    public static boolean initialize() {
        try {
            return FirebaseCrashlytics.getInstance() != null;
        } catch (RuntimeException error) {
            return false;
        }
    }

    public static void logMessage(String message, long requestId) {
        try {
            FirebaseCrashlytics.getInstance().log(message);
            complete(requestId);
        } catch (RuntimeException error) {
            failLocalCall(requestId, error);
        }
    }

    public static void setUserId(String userId, long requestId) {
        try {
            FirebaseCrashlytics.getInstance().setUserId(userId);
            complete(requestId);
        } catch (RuntimeException error) {
            failLocalCall(requestId, error);
        }
    }

    public static void setCollectionEnabled(boolean enabled, long requestId) {
        try {
            FirebaseCrashlytics.getInstance().setCrashlyticsCollectionEnabled(enabled);
            complete(requestId);
        } catch (RuntimeException error) {
            failLocalCall(requestId, error);
        }
    }

    public static void setCustomKey(String key, String text, byte type, long integer, double decimal, long requestId) {
        try {
            setCustomKey(FirebaseCrashlytics.getInstance(), key, text, type, integer, decimal);
            complete(requestId);
        } catch (RuntimeException error) {
            failLocalCall(requestId, error);
        }
    }

    public static void setCustomKeys(String[] keys, String[] texts, byte[] types, long[] integers, double[] decimals,
            long requestId) {
        try {
            FirebaseCrashlytics crashlytics = FirebaseCrashlytics.getInstance();
            for (int i = 0; i < keys.length; i++) {
                setCustomKey(crashlytics, keys[i], texts[i], types[i], integers[i], decimals[i]);
            }
            complete(requestId);
        } catch (RuntimeException error) {
            failLocalCall(requestId, error);
        }
    }

    private static void setCustomKey(FirebaseCrashlytics crashlytics, String key, String text, byte type, long integer,
            double decimal) {
        // Values match KeyType in crashlytics_android.cpp.
        switch (type) {
            case 0: crashlytics.setCustomKey(key, text); break;
            case 1: crashlytics.setCustomKey(key, integer != 0); break;
            case 2: crashlytics.setCustomKey(key, integer); break;
            case 3: crashlytics.setCustomKey(key, decimal); break;
            default: throw new IllegalArgumentException("Invalid custom key type");
        }
    }

    public static void recordError(String name, String message, String[] functions, String[] files, int[] lines,
            long requestId) {
        try {
            StackTraceElement[] stack = new StackTraceElement[lines.length];
            for (int i = 0; i < stack.length; i++) {
                stack[i] = new StackTraceElement("GDScript", functions[i], files[i], lines[i]);
            }
            GodotNonfatalError error = new GodotNonfatalError(name, message);
            error.setStackTrace(stack);
            FirebaseCrashlytics.getInstance().recordException(error);
            complete(requestId);
        } catch (RuntimeException error) {
            failLocalCall(requestId, error);
        }
    }

    public static void request(String operation, long requestId) {
        try {
            FirebaseCrashlytics crashlytics = FirebaseCrashlytics.getInstance();
            switch (operation) {
                case "is_collection_enabled":
                    succeed(requestId, crashlytics.isCrashlyticsCollectionEnabled());
                    return;
                case "did_crash_previous_execution":
                    succeed(requestId, crashlytics.didCrashOnPreviousExecution());
                    return;
                case "check_unsent_reports":
                    if (crashlytics.isCrashlyticsCollectionEnabled()) {
                        succeed(requestId, false);
                    } else {
                        crashlytics.checkForUnsentReports().addOnCompleteListener(task -> {
                            if (task.isSuccessful()) succeed(requestId, Boolean.TRUE.equals(task.getResult()));
                            else fail(requestId, "Crashlytics report check failed");
                        });
                    }
                    return;
                case "send_unsent_reports":
                    crashlytics.sendUnsentReports();
                    break;
                case "delete_unsent_reports":
                    crashlytics.deleteUnsentReports();
                    break;
                default:
                    throw new IllegalArgumentException("Unknown Crashlytics operation");
            }
            complete(requestId);
        } catch (Exception error) {
            failLocalCall(requestId, error);
        }
    }

    private static void failLocalCall(long id, Exception error) {
        fail(id, "Crashlytics local call failed: " + error.getClass().getSimpleName());
    }

    private static void complete(long id) { nativeComplete(id, 0, "", false, false); }
    private static void succeed(long id, boolean value) { nativeComplete(id, 0, "", true, value); }
    private static void fail(long id, String message) { nativeComplete(id, -3, message, false, false); }
    private static native void nativeComplete(long id, int code, String message, boolean hasValue, boolean value);

    // Android's report type is this class; the caller's GDScript name is retained in its message.
    private static final class GodotNonfatalError extends RuntimeException {
        GodotNonfatalError(String name, String message) { super(name + ": " + message); }
    }
}
