import React from 'react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Clock, Mail, LogOut, CheckCircle2, RefreshCw } from 'lucide-react';
import { motion } from '@/components/ui/motion';

interface PendingUserProps {
  user: {
    id: number;
    username: string;
    email: string;
  };
  onLogout: () => void;
}

const steps = [
  { label: 'Account Created', sub: 'Your registration was successful', status: 'done' as const },
  { label: 'Waiting for Approval', sub: 'Administrator review in progress', status: 'current' as const },
  { label: 'Access Granted', sub: 'Full system access', status: 'upcoming' as const },
];

const PendingUser: React.FC<PendingUserProps> = ({ user, onLogout }) => {
  return (
    <div className="min-h-screen mesh-gradient flex items-center justify-center p-4">
      <motion.div
        className="w-full max-w-md"
        initial={{ opacity: 0, y: 24, scale: 0.97 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ type: 'spring', stiffness: 120, damping: 14 }}
      >
        <Card className="glass-card border-0 shadow-2xl overflow-hidden">
          <div className="h-[2px] bg-gradient-to-r from-transparent via-amber-500 to-transparent" />
          <CardHeader className="text-center pt-8 pb-4">
            <motion.div
              className="w-16 h-16 rounded-2xl bg-gradient-to-br from-amber-500 to-orange-500 flex items-center justify-center mx-auto mb-4 shadow-lg shadow-amber-500/20"
              initial={{ scale: 0.8, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              transition={{ type: 'spring', stiffness: 200, damping: 14, delay: 0.1 }}
            >
              <Clock className="w-7 h-7 text-white" />
            </motion.div>
            <CardTitle className="text-xl font-bold text-foreground">
              Account Pending Approval
            </CardTitle>
            <CardDescription className="text-muted-foreground text-sm">
              Your account is waiting for administrator approval
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-6 pb-8">
            <Alert className="border-amber-500/20 bg-amber-500/5">
              <Mail className="h-4 w-4 text-amber-600 dark:text-amber-400" />
              <AlertDescription className="text-foreground/80 text-sm">
                Welcome, <strong className="text-foreground">{user.username}</strong>! Your account has been created successfully,
                but requires approval from an administrator before you can access the system.
              </AlertDescription>
            </Alert>

            <div className="rounded-xl bg-secondary/30 border border-border/30 p-5 space-y-0">
              {steps.map((step, i) => (
                <div key={i} className="flex items-start gap-3 relative">
                  {/* Connector line */}
                  {i < steps.length - 1 && (
                    <div className={`absolute left-4 top-9 w-px h-6 ${
                      step.status === 'done' ? 'bg-emerald-500/40' : 'bg-border/50'
                    }`} />
                  )}
                  <div className={`w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0 mt-0.5 ${
                    step.status === 'done'
                      ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400'
                      : step.status === 'current'
                        ? 'bg-amber-500/15 text-amber-600 dark:text-amber-400'
                        : 'bg-muted text-muted-foreground/40'
                  }`}>
                    {step.status === 'done' ? (
                      <CheckCircle2 className="w-4 h-4" />
                    ) : step.status === 'current' ? (
                      <Clock className="w-4 h-4" />
                    ) : (
                      <span className="text-xs font-semibold">{i + 1}</span>
                    )}
                  </div>
                  <div className={`pb-5 ${
                    step.status === 'upcoming' ? 'opacity-40' : ''
                  }`}>
                    <p className="text-sm font-medium text-foreground">{step.label}</p>
                    <p className="text-xs text-muted-foreground mt-0.5">{step.sub}</p>
                  </div>
                </div>
              ))}
            </div>

            <div className="text-center space-y-4">
              <p className="text-sm text-muted-foreground leading-relaxed">
                You’ll receive a notification once your account is approved.
                Check back later or contact your administrator.
              </p>
              <div className="flex gap-3">
                <Button
                  variant="outline"
                  onClick={() => window.location.reload()}
                  className="flex-1 rounded-xl border-border/60 hover:bg-secondary/60 h-10"
                >
                  <RefreshCw className="w-4 h-4 mr-2" />
                  Check Status
                </Button>
                <Button
                  variant="outline"
                  onClick={onLogout}
                  className="flex-1 rounded-xl border-border/60 hover:bg-red-500/10 hover:text-red-600 hover:border-red-500/30 h-10"
                >
                  <LogOut className="w-4 h-4 mr-2" />
                  Logout
                </Button>
              </div>
            </div>
          </CardContent>
        </Card>
      </motion.div>
    </div>
  );
};

export default PendingUser;