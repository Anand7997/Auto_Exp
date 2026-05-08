import React, { useState, useCallback } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from '@/components/ui/dialog';
import { Loader2, Eye, EyeOff, Mail, User, Lock, KeyRound } from 'lucide-react';

type StrengthLevel = 0 | 1 | 2 | 3 | 4;

function getPasswordStrength(pwd: string): StrengthLevel {
  if (!pwd) return 0;
  let score = 0;
  if (pwd.length >= 8) score++;
  if (/[A-Z]/.test(pwd)) score++;
  if (/[0-9]/.test(pwd)) score++;
  if (/[^A-Za-z0-9]/.test(pwd)) score++;
  return score as StrengthLevel;
}

const STRENGTH_LABELS = ['', 'Weak', 'Fair', 'Strong', 'Very Strong'];
const STRENGTH_COLORS = ['', 'bg-red-500', 'bg-yellow-500', 'bg-blue-500', 'bg-green-500'];
const STRENGTH_TEXT   = ['', 'text-red-500', 'text-yellow-500', 'text-blue-500', 'text-green-500'];
import { useToast } from '@/hooks/use-toast';
import { AuthSession } from '@/auth/session';
import { buildApiUrl } from '@/config/api';
import LogoImage from '@/qa-talyst-logo.svg';
import { motion, AnimatePresence, Float } from '@/components/ui/motion';

interface LoginProps {
  onLoginSuccess: (session: AuthSession) => void;
  onSwitchToSignup: () => void;
}

const Login: React.FC<LoginProps> = ({ onLoginSuccess, onSwitchToSignup }) => {
  const [activeTab, setActiveTab] = useState('signin');
  const [isLoading, setIsLoading] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [signupStrength, setSignupStrength] = useState<StrengthLevel>(0);
  const [forgotOpen, setForgotOpen] = useState(false);
  const [forgotEmail, setForgotEmail] = useState('');
  const [forgotSent, setForgotSent] = useState(false);
  const [forgotLoading, setForgotLoading] = useState(false);

  // Sign In form state
  const [signinData, setSigninData] = useState({
    email: '',
    password: ''
  });

  // Sign Up form state
  const [signupData, setSignupData] = useState({
    username: '',
    email: '',
    password: '',
    confirmPassword: ''
  });

  const { toast } = useToast();

  const handleSignupPasswordChange = useCallback((val: string) => {
    setSignupData(prev => ({ ...prev, password: val }));
    setSignupStrength(getPasswordStrength(val));
  }, []);

  const handleForgotPassword = async () => {
    if (!forgotEmail.trim()) return;
    setForgotLoading(true);
    try {
      const response = await fetch(buildApiUrl('/api/auth/reset-request'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: forgotEmail }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(result.error || 'Password reset is not available.');
      }
      setForgotSent(true);
    } catch (error: any) {
      toast({ title: 'Error', description: error.message || 'Could not send reset email. Try again.', variant: 'destructive' });
    } finally {
      setForgotLoading(false);
    }
  };

  const handleSigninSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsLoading(true);
    setError('');

    try {
      const response = await fetch(buildApiUrl('/api/auth/login'), {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(signinData),
      });

      const result = await response.json();

      if (response.ok) {
        // Check if user is approved
        const userStatus = result.user?.status || 'Approved'; // Assume approved if not specified
        if (userStatus === 'Pending') {
          setError('Your request has been sent. Please wait for admin approval.');
          toast({
            title: "Approval Pending",
            description: "Your account is pending admin approval. Please check back later.",
            variant: "destructive"
          });
          return;
        } else if (userStatus === 'Rejected') {
          setError('Your account has been rejected. Please contact the administrator.');
          toast({
            title: "Account Rejected",
            description: "Your account has been rejected. Please contact the administrator.",
            variant: "destructive"
          });
          return;
        }

        toast({
          title: "Login Successful",
          description: `Welcome back, ${result.user.username}!`,
        });
        onLoginSuccess(result);
      } else {
        setError(result.error || 'Login failed');
      }
    } catch (error) {
      setError('Network error. Please try again.');
    } finally {
      setIsLoading(false);
    }
  };

  const handleSignupSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsLoading(true);
    setError('');

    // Validate passwords match
    if (signupData.password !== signupData.confirmPassword) {
      setError('Passwords do not match');
      setIsLoading(false);
      return;
    }

    try {
      const response = await fetch(buildApiUrl('/api/signup'), {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          username: signupData.username,
          email: signupData.email,
          password: signupData.password
        }),
      });

      const result = await response.json();

      if (response.ok) {
        toast({
          title: "Registration Successful",
          description: "Your account has been created. Please sign in.",
        });
        // Switch to sign in tab and pre-fill email
        setActiveTab('signin');
        setSigninData({ email: signupData.email, password: '' });
        setSignupData({ username: '', email: '', password: '', confirmPassword: '' });
      } else {
        setError(result.error || 'Registration failed');
      }
    } catch (error) {
      setError('Network error. Please try again.');
      console.error('Signup error:', error);
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="min-h-screen mesh-gradient particle-bg flex items-center justify-center p-4 overflow-hidden">
      {/* Floating orbs background – Framer Motion physics */}
      <div className="fixed inset-0 pointer-events-none overflow-hidden">
        <Float amplitude={18} duration={8}>
          <div className="absolute -top-40 -left-40 w-80 h-80 bg-purple-600/20 rounded-full blur-[100px]" />
        </Float>
        <Float amplitude={14} duration={10}>
          <div className="absolute -bottom-40 -right-40 w-96 h-96 bg-cyan-500/15 rounded-full blur-[120px]" />
        </Float>
        <Float amplitude={10} duration={7}>
          <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-64 h-64 bg-pink-500/10 rounded-full blur-[80px]" />
        </Float>
      </div>

      <div className="relative z-10 w-full max-w-md">
        {/* Logo area – scale-in */}
        <motion.div
          className="text-center mb-8"
          initial={{ opacity: 0, y: -30, scale: 0.9 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          transition={{ type: 'spring', stiffness: 120, damping: 14 }}
        >
          <div className="relative inline-flex items-center justify-center">
            <motion.div
              className="absolute inset-8 rounded-full bg-cyan-500/15 blur-3xl"
              animate={{ opacity: [0.4, 0.8, 0.4], scale: [0.95, 1.08, 0.95] }}
              transition={{ duration: 4, repeat: Infinity, ease: 'easeInOut' }}
            />
            <img
              src={LogoImage}
              alt="QA-talyst logo"
              className="relative w-full max-w-[380px] object-contain drop-shadow-[0_16px_28px_rgba(8,145,178,0.28)]"
            />
          </div>
        </motion.div>

        <motion.div
          initial={{ opacity: 0, y: 30, scale: 0.96 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          transition={{ type: 'spring', stiffness: 100, damping: 16, delay: 0.15 }}
        >
          <Card className="glass-card border-0 shadow-2xl overflow-hidden">
            {/* Animated top border */}
            <div className="h-[2px] bg-gradient-to-r from-transparent via-purple-500 to-transparent animate-shimmer" />
          
          <CardHeader className="text-center pb-2 pt-6">
            <CardTitle className="text-xl font-bold text-foreground">
              Welcome Back
            </CardTitle>
            <CardDescription className="text-muted-foreground text-sm">
              Sign in to your automation workspace
            </CardDescription>
          </CardHeader>
          <CardContent className="pb-6">
            <Tabs value={activeTab} onValueChange={setActiveTab} className="w-full">
              <TabsList className="grid w-full grid-cols-2 bg-secondary/50 backdrop-blur-sm border border-border/50 p-1 rounded-xl">
                <TabsTrigger value="signin" className="rounded-lg data-[state=active]:bg-gradient-to-r data-[state=active]:from-purple-600 data-[state=active]:to-violet-600 data-[state=active]:text-white data-[state=active]:shadow-lg transition-all duration-300">Sign In</TabsTrigger>
                <TabsTrigger value="signup" className="rounded-lg data-[state=active]:bg-gradient-to-r data-[state=active]:from-cyan-600 data-[state=active]:to-blue-600 data-[state=active]:text-white data-[state=active]:shadow-lg transition-all duration-300">Sign Up</TabsTrigger>
              </TabsList>

              <TabsContent value="signin" className="space-y-4 mt-6">
                <form onSubmit={handleSigninSubmit} className="space-y-4">
                  <div className="space-y-2">
                    <Label htmlFor="signin-email" className="text-sm font-medium text-foreground/80">Email</Label>
                    <div className="relative group">
                      <Mail className="absolute left-3 top-3 h-4 w-4 text-muted-foreground group-focus-within:text-purple-600 transition-colors" />
                      <Input
                        id="signin-email"
                        type="email"
                        placeholder="Enter your email"
                        value={signinData.email}
                        onChange={(e) => setSigninData(prev => ({ ...prev, email: e.target.value }))}
                        className="pl-10 bg-secondary/30 border-border/50 focus:border-purple-500/50 focus:ring-purple-500/20 transition-all duration-300 rounded-xl"
                        required
                      />
                    </div>
                  </div>

                  <div className="space-y-2">
                    <Label htmlFor="signin-password" className="text-sm font-medium text-foreground/80">Password</Label>
                    <div className="relative group">
                      <Lock className="absolute left-3 top-3 h-4 w-4 text-muted-foreground group-focus-within:text-purple-600 transition-colors" />
                      <Input
                        id="signin-password"
                        type={showPassword ? 'text' : 'password'}
                        placeholder="Enter your password"
                        value={signinData.password}
                        onChange={(e) => setSigninData(prev => ({ ...prev, password: e.target.value }))}
                        className="pl-10 pr-10 bg-secondary/30 border-border/50 focus:border-purple-500/50 focus:ring-purple-500/20 transition-all duration-300 rounded-xl"
                        required
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword(!showPassword)}
                        className="absolute right-3 top-3 text-muted-foreground hover:text-purple-600 transition-colors"
                        aria-label={showPassword ? 'Hide password' : 'Show password'}
                      >
                        {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                      </button>
                    </div>
                  </div>

                  <div className="flex justify-end -mt-1">
                    <button
                      type="button"
                      onClick={() => { setForgotOpen(true); setForgotSent(false); setForgotEmail(''); }}
                      className="text-xs text-muted-foreground hover:text-purple-600 transition-colors underline-offset-2 hover:underline"
                    >
                      Forgot password?
                    </button>
                  </div>

                  <AnimatePresence mode="wait">
                    {error && (
                      <motion.div
                        key="signin-error"
                        initial={{ opacity: 0, y: -8, height: 0 }}
                        animate={{ opacity: 1, y: 0, height: 'auto' }}
                        exit={{ opacity: 0, y: -8, height: 0 }}
                        transition={{ type: 'spring', stiffness: 300, damping: 24 }}
                      >
                        <Alert variant="destructive" className="border-red-500/30 bg-red-500/10">
                          <AlertDescription>{error}</AlertDescription>
                        </Alert>
                      </motion.div>
                    )}
                  </AnimatePresence>

                  <motion.div whileHover={{ scale: 1.01 }} whileTap={{ scale: 0.98 }}>
                    <Button type="submit" className="w-full bg-gradient-to-r from-purple-600 to-violet-600 hover:from-purple-500 hover:to-violet-500 text-white shadow-lg shadow-purple-500/25 hover:shadow-purple-500/40 transition-all duration-300 rounded-xl h-11 font-semibold" disabled={isLoading}>
                    {isLoading ? (
                      <>
                        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                        Signing In...
                      </>
                    ) : (
                      'Sign In'
                    )}
                  </Button>
                  </motion.div>
                </form>
              </TabsContent>

              <TabsContent value="signup" className="space-y-4 mt-6">
                <form onSubmit={handleSignupSubmit} className="space-y-4">
                  <div className="space-y-2">
                    <Label htmlFor="signup-username" className="text-sm font-medium text-foreground/80">Username</Label>
                    <div className="relative group">
                      <User className="absolute left-3 top-3 h-4 w-4 text-muted-foreground group-focus-within:text-cyan-600 transition-colors" />
                      <Input
                        id="signup-username"
                        type="text"
                        placeholder="Choose a username"
                        value={signupData.username}
                        onChange={(e) => setSignupData(prev => ({ ...prev, username: e.target.value }))}
                        className="pl-10 bg-secondary/30 border-border/50 focus:border-cyan-500/50 focus:ring-cyan-500/20 transition-all duration-300 rounded-xl"
                        required
                      />
                    </div>
                  </div>

                  <div className="space-y-2">
                    <Label htmlFor="signup-email" className="text-sm font-medium text-foreground/80">Email</Label>
                    <div className="relative group">
                      <Mail className="absolute left-3 top-3 h-4 w-4 text-muted-foreground group-focus-within:text-cyan-600 transition-colors" />
                      <Input
                        id="signup-email"
                        type="email"
                        placeholder="Enter your email"
                        value={signupData.email}
                        onChange={(e) => setSignupData(prev => ({ ...prev, email: e.target.value }))}
                        className="pl-10 bg-secondary/30 border-border/50 focus:border-cyan-500/50 focus:ring-cyan-500/20 transition-all duration-300 rounded-xl"
                        required
                      />
                    </div>
                  </div>

                  <div className="space-y-2">
                    <Label htmlFor="signup-password" className="text-sm font-medium text-foreground/80">Password</Label>
                    <div className="relative group">
                      <Lock className="absolute left-3 top-3 h-4 w-4 text-muted-foreground group-focus-within:text-cyan-600 transition-colors" />
                      <Input
                        id="signup-password"
                        type={showPassword ? 'text' : 'password'}
                        placeholder="Create a password"
                        value={signupData.password}
                        onChange={(e) => handleSignupPasswordChange(e.target.value)}
                        className="pl-10 pr-10 bg-secondary/30 border-border/50 focus:border-cyan-500/50 focus:ring-cyan-500/20 transition-all duration-300 rounded-xl"
                        required
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword(!showPassword)}
                        className="absolute right-3 top-3 text-muted-foreground hover:text-cyan-600 transition-colors"
                      >
                        {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                      </button>
                    </div>
                    {signupData.password && (
                      <div className="space-y-1">
                        <div className="flex gap-1">
                          {[1, 2, 3, 4].map(i => (
                            <div
                              key={i}
                              className={`h-1 flex-1 rounded-full transition-all duration-300 ${
                                i <= signupStrength ? STRENGTH_COLORS[signupStrength] : 'bg-muted'
                              }`}
                            />
                          ))}
                        </div>
                        <p className={`text-xs font-medium ${STRENGTH_TEXT[signupStrength]}`}>
                          {STRENGTH_LABELS[signupStrength]}
                          {signupStrength < 3 && ' — add uppercase, numbers, or symbols'}
                        </p>
                      </div>
                    )}
                  </div>

                  <div className="space-y-2">
                    <Label htmlFor="signup-confirm-password" className="text-sm font-medium text-foreground/80">Confirm Password</Label>
                    <div className="relative group">
                      <Lock className="absolute left-3 top-3 h-4 w-4 text-muted-foreground group-focus-within:text-cyan-600 transition-colors" />
                      <Input
                        id="signup-confirm-password"
                        type={showPassword ? 'text' : 'password'}
                        placeholder="Confirm your password"
                        value={signupData.confirmPassword}
                        onChange={(e) => setSignupData(prev => ({ ...prev, confirmPassword: e.target.value }))}
                        className="pl-10 pr-10 bg-secondary/30 border-border/50 focus:border-cyan-500/50 focus:ring-cyan-500/20 transition-all duration-300 rounded-xl"
                        required
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword(!showPassword)}
                        className="absolute right-3 top-3 text-muted-foreground hover:text-cyan-600 transition-colors"
                      >
                        {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                      </button>
                    </div>
                  </div>

                  <AnimatePresence mode="wait">
                    {error && (
                      <motion.div
                        key="signup-error"
                        initial={{ opacity: 0, y: -8, height: 0 }}
                        animate={{ opacity: 1, y: 0, height: 'auto' }}
                        exit={{ opacity: 0, y: -8, height: 0 }}
                        transition={{ type: 'spring', stiffness: 300, damping: 24 }}
                      >
                        <Alert variant="destructive" className="border-red-500/30 bg-red-500/10">
                          <AlertDescription>{error}</AlertDescription>
                        </Alert>
                      </motion.div>
                    )}
                  </AnimatePresence>

                  <motion.div whileHover={{ scale: 1.01 }} whileTap={{ scale: 0.98 }}>
                    <Button type="submit" className="w-full bg-gradient-to-r from-cyan-600 to-blue-600 hover:from-cyan-500 hover:to-blue-500 text-white shadow-lg shadow-cyan-500/25 hover:shadow-cyan-500/40 transition-all duration-300 rounded-xl h-11 font-semibold" disabled={isLoading}>
                    {isLoading ? (
                      <>
                        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                        Creating Account...
                      </>
                    ) : (
                      'Sign Up'
                    )}
                  </Button>
                  </motion.div>
                </form>
              </TabsContent>
            </Tabs>
          </CardContent>
        </Card>
        </motion.div>

        {/* Bottom decorative text */}
        <motion.p
          className="text-center text-xs text-muted-foreground/50 mt-6"
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.4, duration: 0.5 }}
        >
          Powered by QA-talyst Automation Excellence
        </motion.p>
      </div>

      {/* Forgot Password Dialog */}
      <Dialog open={forgotOpen} onOpenChange={setForgotOpen}>
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <KeyRound className="h-5 w-5 text-primary" />
              Reset Password
            </DialogTitle>
            <DialogDescription>
              Enter your email and we'll send a reset link.
            </DialogDescription>
          </DialogHeader>
          {forgotSent ? (
            <div className="py-4 text-center space-y-2">
              <p className="text-sm font-medium text-green-600 dark:text-green-400">Reset email sent!</p>
              <p className="text-xs text-muted-foreground">Check your inbox for instructions.</p>
              <Button variant="outline" size="sm" className="mt-3" onClick={() => setForgotOpen(false)}>
                Close
              </Button>
            </div>
          ) : (
            <div className="space-y-4 pt-2">
              <div className="relative">
                <Mail className="absolute left-3 top-3 h-4 w-4 text-muted-foreground" />
                <Input
                  type="email"
                  placeholder="your@email.com"
                  value={forgotEmail}
                  onChange={(e) => setForgotEmail(e.target.value)}
                  className="pl-10 rounded-xl"
                />
              </div>
              <Button
                className="w-full bg-gradient-to-r from-purple-600 to-violet-600 text-white rounded-xl"
                onClick={handleForgotPassword}
                disabled={forgotLoading || !forgotEmail.trim()}
              >
                {forgotLoading ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : null}
                Send Reset Link
              </Button>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
};

export default Login;
