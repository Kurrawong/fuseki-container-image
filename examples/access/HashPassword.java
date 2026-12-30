import org.apache.shiro.authc.credential.DefaultPasswordService;

/** Turns a password into a hash for shiro.ini. See README.md. */
public class HashPassword {
    public static void main(String[] args) throws Exception {
        var console = System.console();
        String password = console != null && console.isTerminal()
            ? new String(console.readPassword("Password: "))
            : new String(System.in.readAllBytes()).strip();
        if (password.isEmpty()) throw new IllegalArgumentException("Password is empty");
        System.out.println(new DefaultPasswordService().encryptPassword(password));
    }
}
