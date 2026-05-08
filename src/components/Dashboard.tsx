import React, { useState, useEffect, useCallback } from 'react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Avatar, AvatarFallback } from '@/components/ui/avatar';
import { Badge } from '@/components/ui/badge';
import { Separator } from '@/components/ui/separator';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import {
  User,
  Mail,
  Calendar,
  LogOut,
  Database,
  Sparkles,
  Zap,
  Activity,
  BarChart3,
  Settings,
  TestTube,
  Shield,
  Users,
  FunctionSquare
} from 'lucide-react';
import { useToast } from '@/hooks/use-toast';
import { buildApiUrl } from '@/config/api';
import AuthorizeUsers from './AuthorizeUsers';
import AuthorizeFunctions from './AuthorizeFunctions';
import LogoImage from '@/qa-talyst-logo.svg';
import { motion, AnimatePresence, Float } from '@/components/ui/motion';

interface User {
  id: number;
  username: string;
  email: string;
  role?: string;
  last_login: string;
}

interface DashboardProps {
  user: User;
  onLogout: () => void;
  onEnterApp: () => void;
}

type HealthStatus = { label: string; status: string; ok: boolean };

const Dashboard: React.FC<DashboardProps> = ({ user, onLogout, onEnterApp }) => {
  const [currentTime, setCurrentTime] = useState(new Date());
  const [systemStatuses, setSystemStatuses] = useState<HealthStatus[]>([
    { label: 'Database', status: 'Checking…', ok: true },
    { label: 'Backend', status: 'Checking…', ok: true },
    { label: 'Frontend', status: 'Active', ok: true },
    { label: 'AI Provider', status: 'Checking…', ok: true },
  ]);
  const { toast } = useToast();

  useEffect(() => {
    const timer = setInterval(() => {
      setCurrentTime(new Date());
    }, 1000);
    return () => clearInterval(timer);
  }, []);

  const fetchHealth = useCallback(async () => {
    try {
      const res = await fetch(buildApiUrl('/api/health'));
      if (!res.ok) throw new Error();
      const data = await res.json();
      setSystemStatuses([
        { label: 'Database', status: data.database ? 'Connected' : 'Unreachable', ok: !!data.database },
        { label: 'Backend', status: 'Running', ok: true },
        { label: 'Frontend', status: 'Active', ok: true },
        { label: 'AI Provider', status: data.ai_provider ? 'Ready' : 'Not configured', ok: !!data.ai_provider },
      ]);
    } catch {
      setSystemStatuses(prev => prev.map(s =>
        s.label === 'Database' ? { ...s, status: 'Unreachable', ok: false } : s
      ));
    }
  }, []);

  useEffect(() => {
    void fetchHealth();
    const id = setInterval(() => void fetchHealth(), 60_000);
    return () => clearInterval(id);
  }, [fetchHealth]);

  const handleLogout = () => {
    toast({ title: "Logged Out", description: "You have been successfully logged out." });
    onLogout();
  };

  const formatLastLogin = (lastLogin: string) => {
    try {
      const date = new Date(lastLogin);
      return date.toLocaleString();
    } catch {
      return 'Never';
    }
  };

  return (
    <div className="min-h-screen mesh-gradient particle-bg">
      <div className="fixed inset-0 pointer-events-none overflow-hidden">
        <div className="absolute inset-0 flex items-center justify-center">
          <img
            src={LogoImage}
            alt=""
            aria-hidden="true"
            className="w-[min(64vw,720px)] max-w-none opacity-[0.07] select-none"
          />
        </div>
      </div>

      {/* Floating orbs */}
      <div className="fixed inset-0 pointer-events-none overflow-hidden">
        <Float amplitude={16} duration={8}>
          <div className="absolute -top-40 -right-40 w-80 h-80 bg-purple-600/10 rounded-full blur-[100px]" />
        </Float>
        <Float amplitude={12} duration={10}>
          <div className="absolute -bottom-40 -left-40 w-96 h-96 bg-cyan-500/10 rounded-full blur-[120px]" />
        </Float>
      </div>

      {/* Header */}
      <motion.div
        className="relative z-10 border-b border-border/40 glass-effect"
        initial={{ opacity: 0, y: -20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ type: 'spring', stiffness: 120, damping: 14 }}
      >
        <div className="container mx-auto px-6 py-3.5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="relative">
                <div className="absolute -inset-1 bg-purple-600/20 rounded-xl blur-md" />
                <div className="relative w-10 h-10 bg-gradient-to-br from-purple-600 to-cyan-600 rounded-xl flex items-center justify-center shadow-lg shadow-purple-500/20">
                  <Sparkles className="w-5 h-5 text-white" />
                </div>
              </div>
              <div>
                <h1 className="text-lg font-bold gradient-text leading-tight">
                  QA-talyst Dashboard
                </h1>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Welcome back, <span className="text-purple-600 dark:text-purple-400 font-medium">{user.username}</span>
                </p>
              </div>
            </div>
            <div className="flex items-center gap-3">
              <div className="hidden sm:flex items-center gap-2 glass-card px-3 py-1.5 rounded-lg">
                <p className="text-xs text-muted-foreground font-medium tabular-nums">
                  {currentTime.toLocaleDateString()} {currentTime.toLocaleTimeString()}
                </p>
                <Badge variant="outline" className="text-[10px] bg-green-500/10 text-green-600 border-green-500/30 px-1.5 py-0">
                  <Activity className="w-2.5 h-2.5 mr-0.5" />
                  Online
                </Badge>
              </div>
              <Button variant="outline" size="sm" onClick={handleLogout} className="border-border/50 hover:bg-red-500/10 hover:text-red-500 hover:border-red-500/30 transition-all duration-200 rounded-lg h-8 text-xs">
                <LogOut className="w-3.5 h-3.5 mr-1.5" />
                Logout
              </Button>
            </div>
          </div>
        </div>
      </motion.div>

      {/* Main Content */}
      <div className="relative z-10 container mx-auto px-6 py-8">
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
          {/* User Profile Card */}
          <motion.div
            className="lg:col-span-1"
            initial={{ opacity: 0, x: -30 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ type: 'spring', stiffness: 100, damping: 16, delay: 0.1 }}
          >
            <Card className="glass-card border-border/30 overflow-hidden">
              <div className="h-[2px] bg-gradient-to-r from-purple-600 via-cyan-600 to-purple-600" />
              <CardHeader className="text-center pt-8">
                <div className="relative inline-flex mx-auto mb-4">
                  <motion.div
                    className="absolute inset-0 bg-purple-600/30 rounded-full blur-xl"
                    animate={{ opacity: [0.3, 0.7, 0.3], scale: [0.95, 1.05, 0.95] }}
                    transition={{ duration: 3, repeat: Infinity, ease: 'easeInOut' }}
                  />
                  <Avatar className="w-20 h-20 relative">
                    <AvatarFallback className="text-2xl font-bold bg-gradient-to-br from-purple-600 to-cyan-600 text-white">
                      {user.username.charAt(0).toUpperCase()}
                    </AvatarFallback>
                  </Avatar>
                </div>
                <CardTitle className="text-xl gradient-text">{user.username}</CardTitle>
                <CardDescription className="text-muted-foreground">User ID: {user.id}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 px-5 pb-6">
                <div className="flex items-center gap-3 px-3 py-2.5 rounded-xl bg-secondary/30 border border-border/20 transition-colors hover:bg-secondary/40">
                  <Mail className="w-4 h-4 text-purple-600 dark:text-purple-400 flex-shrink-0" />
                  <span className="text-sm text-foreground/80 truncate">{user.email}</span>
                </div>
                <div className="flex items-center gap-3 px-3 py-2.5 rounded-xl bg-secondary/30 border border-border/20 transition-colors hover:bg-secondary/40">
                  <Calendar className="w-4 h-4 text-cyan-600 dark:text-cyan-400 flex-shrink-0" />
                  <span className="text-sm text-foreground/80">
                    Last Login: {formatLastLogin(user.last_login)}
                  </span>
                </div>
                <Separator className="bg-border/20 my-1" />
                <div className="flex items-center justify-center gap-2 flex-wrap">
                  <Badge variant="outline" className="bg-green-500/10 text-green-600 border-green-500/30 text-xs">
                    <Database className="w-3 h-3 mr-1" />
                    Active User
                  </Badge>
                  {user.role && (
                    <Badge variant="outline" className={`text-xs ${user.role === 'Admin' ? 'bg-purple-500/10 text-purple-600 border-purple-500/30' : 'bg-cyan-500/10 text-cyan-600 border-cyan-500/30'}`}>
                      <Shield className="w-3 h-3 mr-1" />
                      {user.role}
                    </Badge>
                  )}
                </div>
              </CardContent>
            </Card>
          </motion.div>

          {/* Main Dashboard Content */}
          <motion.div
            className="lg:col-span-2"
            initial={{ opacity: 0, x: 30 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ type: 'spring', stiffness: 100, damping: 16, delay: 0.2 }}
          >
            <Tabs defaultValue="dashboard" className="w-full">
              <TabsList className="grid w-full grid-cols-3 glass-card p-1 rounded-xl border-0">
                <TabsTrigger value="dashboard" className="rounded-lg data-[state=active]:bg-gradient-to-r data-[state=active]:from-purple-600 data-[state=active]:to-violet-600 data-[state=active]:text-white data-[state=active]:shadow-lg transition-all duration-300">Dashboard</TabsTrigger>
                {user.role === 'Admin' && (
                  <>
                    <TabsTrigger value="users" className="rounded-lg data-[state=active]:bg-gradient-to-r data-[state=active]:from-cyan-600 data-[state=active]:to-blue-600 data-[state=active]:text-white data-[state=active]:shadow-lg transition-all duration-300">User Management</TabsTrigger>
                    <TabsTrigger value="functions" className="rounded-lg data-[state=active]:bg-gradient-to-r data-[state=active]:from-orange-600 data-[state=active]:to-red-600 data-[state=active]:text-white data-[state=active]:shadow-lg transition-all duration-300">Function Access</TabsTrigger>
                  </>
                )}
              </TabsList>

              <TabsContent value="dashboard" className="space-y-6 mt-6">
                {/* Welcome Message */}
                <Card className="overflow-hidden border-0 neon-glow-purple">
                  <div className="bg-gradient-to-r from-purple-600 via-violet-600 to-cyan-600 p-[1px] rounded-xl">
                    <CardContent className="p-6 bg-card rounded-xl">
                      <div className="flex items-center space-x-4">
                        <div className="relative">
                          <div className="absolute inset-0 bg-purple-600/30 rounded-xl blur-md animate-pulse-glow" />
                          <div className="relative w-12 h-12 bg-gradient-to-br from-purple-600 to-cyan-600 rounded-xl flex items-center justify-center">
                            <Zap className="w-6 h-6 text-white" />
                          </div>
                        </div>
                        <div>
                          <h2 className="text-2xl font-bold gradient-text">Welcome to QA-talyst!</h2>
                          <p className="text-muted-foreground">
                            QA-talyst is ready for your smart testing workflow.
                          </p>
                        </div>
                      </div>
                    </CardContent>
                  </div>
                </Card>

                {/* Quick Actions */}
                <Card className="glass-card border-border/30 overflow-hidden">
                  <div className="h-[2px] bg-gradient-to-r from-purple-600 to-cyan-600" />
                  <CardHeader>
                    <CardTitle className="flex items-center text-foreground">
                      <Settings className="w-5 h-5 mr-2 text-purple-600" />
                      Quick Actions
                    </CardTitle>
                    <CardDescription>
                      Access the main testing framework features
                    </CardDescription>
                  </CardHeader>
                  <CardContent>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      <Button
                        onClick={onEnterApp}
                        className="h-20 flex flex-col items-center justify-center space-y-2 bg-gradient-to-r from-purple-600 to-violet-600 hover:from-purple-500 hover:to-violet-500 text-white shadow-lg shadow-purple-500/25 hover:shadow-purple-500/40 transition-all duration-300 rounded-xl hover-lift"
                        size="lg"
                      >
                        <TestTube className="w-6 h-6" />
                        <span>Enter Testing Framework</span>
                      </Button>

                      <Button
                        variant="outline"
                        className="h-20 flex flex-col items-center justify-center space-y-2 border-border/50 bg-secondary/30 hover:bg-cyan-500/10 hover:border-cyan-500/30 transition-all duration-300 rounded-xl"
                        size="lg"
                        onClick={onEnterApp}
                      >
                        <BarChart3 className="w-6 h-6 text-cyan-500" />
                        <span>View Analytics</span>
                      </Button>
                    </div>
                  </CardContent>
                </Card>

                {/* System Status */}
                <Card className="glass-card border-border/30 overflow-hidden">
                  <div className="h-[2px] bg-gradient-to-r from-green-600 to-cyan-600" />
                  <CardHeader>
                    <CardTitle className="flex items-center text-foreground">
                      <Activity className="w-5 h-5 mr-2 text-green-600" />
                      System Status
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <motion.div
                      className="grid grid-cols-2 md:grid-cols-4 gap-3"
                      initial="hidden"
                      animate="visible"
                      variants={{ hidden: {}, visible: { transition: { staggerChildren: 0.08, delayChildren: 0.2 } } }}
                    >
                      {systemStatuses.map((item, i) => (
                        <motion.div
                          key={i}
                          variants={{ hidden: { opacity: 0, y: 16 }, visible: { opacity: 1, y: 0 } }}
                          transition={{ type: 'spring', stiffness: 200, damping: 20 }}
                          whileHover={{ y: -2, scale: 1.03 }}
                          className="text-center p-4 rounded-xl bg-secondary/20 border border-border/20 hover:bg-secondary/30 hover:border-border/40 transition-colors duration-200 group cursor-default"
                        >
                          <div className="flex justify-center mb-2.5">
                            <span className="relative flex h-2.5 w-2.5">
                              <span className={`animate-ping absolute inline-flex h-full w-full rounded-full ${item.ok ? 'bg-green-400' : 'bg-red-400'} opacity-50`} />
                              <span className={`relative inline-flex rounded-full h-2.5 w-2.5 ${item.ok ? 'bg-green-500' : 'bg-red-500'}`} />
                            </span>
                          </div>
                          <p className="text-sm font-semibold text-foreground">{item.label}</p>
                          <p className={`text-[11px] mt-0.5 ${item.ok ? 'text-green-600 dark:text-green-400' : 'text-red-600 dark:text-red-400'}`}>{item.status}</p>
                        </motion.div>
                      ))}
                    </motion.div>
                  </CardContent>
                </Card>
              </TabsContent>

              {user.role === 'Admin' && (
                <>
                  <TabsContent value="users" className="mt-6">
                    <AuthorizeUsers currentUser={user} />
                  </TabsContent>

                  <TabsContent value="functions" className="mt-6">
                    <AuthorizeFunctions onFunctionSelect={() => {}} />
                  </TabsContent>
                </>
              )}
            </Tabs>
          </motion.div>
        </div>
      </div>
    </div>
  );
};

export default Dashboard;
