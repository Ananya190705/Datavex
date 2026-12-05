
import { useState } from "react";
import {
  Sparkles,
  Mail,
  LockKeyhole,
  Eye,
  EyeOff,
  ArrowRight,
} from "lucide-react";

import { loginUser, registerUser } from "./api";
import Dashboard from "./Dashboard";
import "./App.css";


function App() {
  const savedUser = localStorage.getItem("user");
  const savedToken = localStorage.getItem("access_token");

  const [isAuthenticated, setIsAuthenticated] = useState(
    Boolean(savedToken && savedUser)
  );

  const [user, setUser] = useState(
    savedUser ? JSON.parse(savedUser) : null
  );

  const [isLogin, setIsLogin] = useState(true);
  const [showPassword, setShowPassword] = useState(false);

  const [formData, setFormData] = useState({
    email: "",
    password: "",
  });

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");


  // HANDLE INPUT CHANGES
  const handleChange = (e) => {
    setFormData({
      ...formData,
      [e.target.name]: e.target.value,
    });

    setError("");
    setSuccess("");
  };


  // LOGIN AND REGISTRATION
  const handleSubmit = async (e) => {
    e.preventDefault();

    setLoading(true);
    setError("");
    setSuccess("");

    const email = formData.email.trim().toLowerCase();
    const password = formData.password;

    try {
      if (isLogin) {
        // LOGIN EXISTING USER

        const data = await loginUser(email, password);

        const loggedInUser = {
          user_id: data.user_id,
          email: data.email,
          role: data.role,
        };

        localStorage.setItem(
          "access_token",
          data.access_token
        );

        localStorage.setItem(
          "user",
          JSON.stringify(loggedInUser)
        );

        setUser(loggedInUser);
        setIsAuthenticated(true);

      } else {
        // REGISTER NEW USER

        await registerUser(email, password);

        setIsLogin(true);

        setFormData({
          email,
          password: "",
        });

        setShowPassword(false);

        setSuccess(
          "Your account has been created successfully. Please sign in."
        );
      }

    } catch (err) {
      setError(err.message);

    } finally {
      setLoading(false);
    }
  };


  // SWITCH BETWEEN LOGIN AND SIGNUP
  const switchMode = () => {
    setIsLogin(!isLogin);

    setShowPassword(false);
    setError("");
    setSuccess("");

    setFormData({
      email: "",
      password: "",
    });
  };


  // LOGOUT
  const handleLogout = () => {
    localStorage.removeItem("access_token");
    localStorage.removeItem("user");

    setUser(null);
    setIsAuthenticated(false);
    setIsLogin(true);

    setFormData({
      email: "",
      password: "",
    });

    setError("");
    setSuccess("");
  };


  // SHOW DASHBOARD AFTER LOGIN
  if (isAuthenticated) {
    return (
      <Dashboard
        user={user}
        onLogout={handleLogout}
      />
    );
  }


  // LOGIN / SIGNUP PAGE
  return (
    <div className="auth-page">

      <div className="background-pattern"></div>
      <div className="background-orb orb-one"></div>
      <div className="background-orb orb-two"></div>
      <div className="background-orb orb-three"></div>


      <div className="auth-card">

        {/* LOGO */}
        <div className="card-logo">
          <div className="card-logo-icon">
            <Sparkles size={21} />
          </div>

          <span>FunctionAI</span>
        </div>


        {/* HEADING */}
        <div className="form-heading">
          <h2>
            {isLogin
              ? "Welcome back!"
              : "Create your account"}
          </h2>

          <p>
            {isLogin
              ? "Sign in to continue to your workspace."
              : "Create your account to get started with FunctionAI."}
          </p>
        </div>


        {/* AUTHENTICATION FORM */}
        <form onSubmit={handleSubmit}>

          {/* EMAIL */}
          <div className="form-group">
            <label htmlFor="email">
              Email Address
            </label>

            <div className="input-wrapper">
              <Mail size={18} />

              <input
                id="email"
                type="email"
                name="email"
                placeholder="you@example.com"
                value={formData.email}
                onChange={handleChange}
                autoComplete="email"
                required
              />
            </div>
          </div>


          {/* PASSWORD */}
          <div className="form-group">
            <label htmlFor="password">
              Password
            </label>

            <div className="input-wrapper">
              <LockKeyhole size={18} />

              <input
                id="password"
                type={showPassword ? "text" : "password"}
                name="password"
                placeholder={
                  isLogin
                    ? "Enter your password"
                    : "Create a password (minimum 6 characters)"
                }
                value={formData.password}
                onChange={handleChange}
                autoComplete={
                  isLogin ? "current-password" : "new-password"
                }
                minLength={isLogin ? undefined : 6}
                required
              />

              <button
                type="button"
                className="password-toggle"
                onClick={() =>
                  setShowPassword(!showPassword)
                }
                aria-label="Toggle password visibility"
              >
                {showPassword
                  ? <EyeOff size={18} />
                  : <Eye size={18} />}
              </button>
            </div>
          </div>


          {/* FORGOT PASSWORD */}
          {isLogin && (
            <div className="forgot-password">
              <button
                type="button"
                disabled
                title="Password recovery is not implemented yet"
              >
                Forgot password?
              </button>
            </div>
          )}


          {/* ERROR AND SUCCESS MESSAGES */}
          {error && (
            <p className="auth-error">
              {error}
            </p>
          )}

          {success && (
            <p className="auth-success">
              {success}
            </p>
          )}


          {/* SUBMIT */}
          <button
            type="submit"
            className="submit-btn"
            disabled={loading}
          >
            {loading
              ? "Please wait..."
              : isLogin
                ? "Sign In"
                : "Create Account"}

            {!loading && <ArrowRight size={18} />}
          </button>

        </form>


        {/* SWITCH LOGIN / SIGNUP */}
        <div className="auth-switch">
          {isLogin
            ? "Don't have an account?"
            : "Already have an account?"}

          <button
            type="button"
            onClick={switchMode}
          >
            {isLogin
              ? "Create account"
              : "Sign in"}
          </button>
        </div>


        <div className="card-divider"></div>


        {/* SECURITY NOTE */}
        <div className="secure-note">
          <LockKeyhole size={14} />
          Secure access to your workspace
        </div>

      </div>
    </div>
  );
}

export default App;
