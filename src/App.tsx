import React from 'react';
import { Toaster } from "@/components/ui/toaster";
import { Toaster as Sonner } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
import Index from "./pages/Index";
import NotFound from "./pages/NotFound";
import Login from "./components/Login";
import Signup from "./components/Signup";
import Dashboard from "./components/Dashboard";
import PendingUser from "./components/PendingUser";
import { AuthSession } from "./auth/session";
import { useAuth } from "./auth/useAuth";
import { AnimatePresence, motion } from 'framer-motion';
import { ErrorBoundary } from '@/components/ErrorBoundary';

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
        <motion.div
          className="relative"
          initial={{ opacity: 0, scale: 0.8 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ type: 'spring', stiffness: 200, damping: 20 }}
        >
          <motion.div
            className="absolute inset-0 bg-purple-600/20 rounded-full blur-xl"
            animate={{ opacity: [0.3, 0.7, 0.3], scale: [0.95, 1.05, 0.95] }}
            transition={{ duration: 2, repeat: Infinity, ease: 'easeInOut' }}
          />
          <div className="relative animate-spin-slow rounded-full h-20 w-20 border-2 border-transparent border-t-purple-500 border-r-cyan-500"></div>
          <div className="absolute inset-3 animate-spin-slow rounded-full border-2 border-transparent border-b-pink-500 border-l-violet-500" style={{ animationDirection: 'reverse', animationDuration: '5s' }}></div>
        </motion.div>
      </div>
    );
  }

  return (
    <BrowserRouter>
      <TooltipProvider>
        <Toaster />
        <Sonner />
        <AnimatedRoutes
          isAuthenticated={isAuthenticated}
          user={user}
          handleLoginSuccess={handleLoginSuccess}
          handleSignupSuccess={handleSignupSuccess}
          handleEnterApp={handleEnterApp}
          logout={logout}
        />
      </TooltipProvider>
    </BrowserRouter>
  );
};

/** Inner component so useLocation() is inside BrowserRouter */
function AnimatedRoutes({
  isAuthenticated,
  user,
  handleLoginSuccess,
  handleSignupSuccess,
  handleEnterApp,
  logout,
}: {
  isAuthenticated: boolean;
  user: any;
  handleLoginSuccess: (s: AuthSession) => void;
  handleSignupSuccess: () => void;
  handleEnterApp: () => void;
  logout: () => Promise<void>;
}) {
  const location = useLocation();

  return (
    <AnimatePresence mode="wait">
      <motion.div
        key={location.pathname}
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        transition={{ duration: 0.2, ease: 'easeInOut' }}
      >
        <Routes location={location}>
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
            element={isAuthenticated ? <ErrorBoundary><Index /></ErrorBoundary> : <Navigate to="/login" replace />}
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
      </motion.div>
    </AnimatePresence>
  );
}

export default App;
