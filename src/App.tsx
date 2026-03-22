import React from 'react';
import { Toaster } from "@/components/ui/toaster";
import { Toaster as Sonner } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import Index from "./pages/Index";
import NotFound from "./pages/NotFound";
import Login from "./components/Login";
import Signup from "./components/Signup";
import Dashboard from "./components/Dashboard";
import PendingUser from "./components/PendingUser";
import { AuthSession } from "./auth/session";
import { useAuth } from "./auth/useAuth";

const App = () => {
  const { user, isAuthenticated, isLoading, completeLogin, logout } = useAuth();

  const handleLoginSuccess = (session: AuthSession) => {
    completeLogin(session);
  };

  const handleSignupSuccess = () => {
    // Signup already redirects back into the login flow.
  };

  const handleEnterApp = () => {
    window.location.href = '/app';
  };

  if (isLoading) {
    return (
      <div className="min-h-screen mesh-gradient flex items-center justify-center">
        <div className="relative">
          <div className="absolute inset-0 bg-purple-600/20 rounded-full blur-xl animate-pulse-glow" />
          <div className="relative animate-spin-slow rounded-full h-20 w-20 border-2 border-transparent border-t-purple-500 border-r-cyan-500"></div>
          <div className="absolute inset-3 animate-spin-slow rounded-full border-2 border-transparent border-b-pink-500 border-l-violet-500" style={{ animationDirection: 'reverse', animationDuration: '5s' }}></div>
        </div>
      </div>
    );
  }

  return (
    <BrowserRouter>
      <TooltipProvider>
        <Toaster />
        <Sonner />
        <Routes>
          <Route
            path="/login"
            element={
              isAuthenticated ? (
                <Navigate to="/dashboard" replace />
              ) : (
                <Login
                  onLoginSuccess={handleLoginSuccess}
                  onSwitchToSignup={() => window.location.href = '/signup'}
                />
              )
            }
          />
          <Route
            path="/signup"
            element={
              isAuthenticated ? (
                <Navigate to="/dashboard" replace />
              ) : (
                <Signup
                  onSignupSuccess={handleSignupSuccess}
                  onSwitchToLogin={() => window.location.href = '/login'}
                />
              )
            }
          />
          <Route
            path="/dashboard"
            element={
              isAuthenticated && user ? (
                user.status === 'Pending' ? (
                  <PendingUser
                    user={user}
                    onLogout={() => { void logout(); }}
                  />
                ) : (
                  <Dashboard
                    user={{
                      id: user.id,
                      username: user.username,
                      email: user.email,
                      role: user.role ?? undefined,
                      last_login: user.last_login ?? '',
                    }}
                    onLogout={() => { void logout(); }}
                    onEnterApp={handleEnterApp}
                  />
                )
              ) : (
                <Navigate to="/login" replace />
              )
            }
          />
          <Route
            path="/app"
            element={isAuthenticated ? <Index /> : <Navigate to="/login" replace />}
          />
          <Route
            path="/"
            element={
              isAuthenticated ? (
                <Navigate to="/dashboard" replace />
              ) : (
                <Navigate to="/login" replace />
              )
            }
          />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </TooltipProvider>
    </BrowserRouter>
  );
};

export default App;
