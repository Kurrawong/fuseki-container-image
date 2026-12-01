package image.datasetinfo;

import jakarta.servlet.http.HttpServletRequest;
import org.apache.shiro.util.ThreadContext;
import org.apache.shiro.web.filter.mgt.PathMatchingFilterChainResolver;
import org.apache.shiro.web.util.WebUtils;

/** Additional deny-only checks AFTER the site's real FMod_Shiro filter. Never
 * dispatch to an admin handler or re-run a user-supplied authentication filter. */
final class AdminAccess {
    static final String ROUTE = "/$/dataset-info";

    static boolean allowed(HttpServletRequest req) {
        var subject = ThreadContext.getSubject();
        if (subject == null || !subject.isAuthenticated() || !subject.hasRole("admin")) return false;
        if (!ROUTE.equals(WebUtils.getPathWithinApplication(req)) ||
                !req.getRequestURI().equals(req.getContextPath() + ROUTE)) return false;
        var env = WebUtils.getWebEnvironment(req.getServletContext());
        if (env == null || !(env.getFilterChainResolver() instanceof PathMatchingFilterChainResolver resolver)
                || resolver.getClass() != PathMatchingFilterChainResolver.class) return false;
        // Don't silently fall through to a looser catch-all when the site has a
        // separate admin chain. Use the *active* INI resolver's own ordered URL
        // patterns and matcher, not a second Shiro policy or a parsed source file.
        String info = firstRule(resolver, ROUTE);
        return ROUTE.equals(info) || (info != null && info.equals(firstRule(resolver, "/$/datasets")));
    }

    private static String firstRule(PathMatchingFilterChainResolver resolver, String path) {
        for (String pattern : resolver.getFilterChainManager().getChainNames()) {
            if (resolver.getPathMatcher().matches(pattern, path)) return pattern;
            // Shiro also attempts a match without a trailing slash on the pattern.
            if (pattern.endsWith("/") && resolver.getPathMatcher().matches(pattern.substring(0, pattern.length()-1), path))
                return pattern;
        }
        return null;
    }
}
