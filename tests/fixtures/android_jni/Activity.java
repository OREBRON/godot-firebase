public final class Activity {
    private int attempts;
    public ClassLoader getClassLoader() {
        attempts++;
        return Activity.class.getClassLoader();
    }
    public static int count(Activity activity) { return activity.attempts; }
    public static boolean ping() { return true; }
    public static boolean fail() { throw new IllegalStateException("test"); }
}
