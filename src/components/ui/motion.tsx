/**
 * Shared Framer Motion components & presets
 * ─────────────────────────────────────────
 * Drop-in animated wrappers that replace CSS-only animations
 * with physics-based, interruptible Framer Motion variants.
 */

import React from 'react';
import {
  motion,
  AnimatePresence,
  type Variants,
  type Transition,
  type MotionProps,
} from 'framer-motion';

// ── Shared spring / tween presets ────────────────────────────

export const spring = {
  gentle: { type: 'spring', stiffness: 120, damping: 14 } as Transition,
  snappy: { type: 'spring', stiffness: 300, damping: 24 } as Transition,
  bouncy: { type: 'spring', stiffness: 400, damping: 17 } as Transition,
  soft:   { type: 'spring', stiffness: 80,  damping: 20 } as Transition,
};

export const ease = {
  smooth: { type: 'tween', ease: [0.16, 1, 0.3, 1], duration: 0.5 } as Transition,
  quick:  { type: 'tween', ease: [0.25, 0.1, 0.25, 1], duration: 0.3 } as Transition,
  slow:   { type: 'tween', ease: [0.16, 1, 0.3, 1], duration: 0.7 } as Transition,
};

// ── Variant presets ──────────────────────────────────────────

export const fadeIn: Variants = {
  hidden:  { opacity: 0 },
  visible: { opacity: 1 },
};

export const fadeInUp: Variants = {
  hidden:  { opacity: 0, y: 24 },
  visible: { opacity: 1, y: 0 },
};

export const fadeInDown: Variants = {
  hidden:  { opacity: 0, y: -20 },
  visible: { opacity: 1, y: 0 },
};

export const fadeInLeft: Variants = {
  hidden:  { opacity: 0, x: -24 },
  visible: { opacity: 1, x: 0 },
};

export const fadeInRight: Variants = {
  hidden:  { opacity: 0, x: 24 },
  visible: { opacity: 1, x: 0 },
};

export const scaleIn: Variants = {
  hidden:  { opacity: 0, scale: 0.92 },
  visible: { opacity: 1, scale: 1 },
};

export const slideInFromBottom: Variants = {
  hidden:  { opacity: 0, y: 40 },
  visible: { opacity: 1, y: 0 },
};

export const popIn: Variants = {
  hidden:  { opacity: 0, scale: 0.8 },
  visible: { opacity: 1, scale: 1 },
};

// Stagger container – wraps children with staggered entrance
export const staggerContainer: Variants = {
  hidden:  {},
  visible: {
    transition: {
      staggerChildren: 0.07,
      delayChildren: 0.1,
    },
  },
};

export const staggerContainerSlow: Variants = {
  hidden:  {},
  visible: {
    transition: {
      staggerChildren: 0.12,
      delayChildren: 0.15,
    },
  },
};

// Page-level entrance / exit
export const pageTransition: Variants = {
  initial: { opacity: 0, y: 12 },
  enter:   { opacity: 1, y: 0 },
  exit:    { opacity: 0, y: -8 },
};

// ── Re-usable wrapper components ─────────────────────────────

interface MotionWrapperProps extends MotionProps {
  children: React.ReactNode;
  className?: string;
  delay?: number;
}

/** Fade-in-up on viewport enter (great for sections/cards) */
export const FadeInUp: React.FC<MotionWrapperProps> = ({
  children,
  className,
  delay = 0,
  ...rest
}) => (
  <motion.div
    initial="hidden"
    animate="visible"
    variants={fadeInUp}
    transition={{ ...spring.gentle, delay }}
    className={className}
    {...rest}
  >
    {children}
  </motion.div>
);

/** Fade-in-down (headers, top bars) */
export const FadeInDown: React.FC<MotionWrapperProps> = ({
  children,
  className,
  delay = 0,
  ...rest
}) => (
  <motion.div
    initial="hidden"
    animate="visible"
    variants={fadeInDown}
    transition={{ ...spring.gentle, delay }}
    className={className}
    {...rest}
  >
    {children}
  </motion.div>
);

/** Scale-in (modals, cards, hero) */
export const ScaleIn: React.FC<MotionWrapperProps> = ({
  children,
  className,
  delay = 0,
  ...rest
}) => (
  <motion.div
    initial="hidden"
    animate="visible"
    variants={scaleIn}
    transition={{ ...spring.snappy, delay }}
    className={className}
    {...rest}
  >
    {children}
  </motion.div>
);

/** Stagger children – wrap a grid/list to auto-stagger entries */
export const StaggerList: React.FC<MotionWrapperProps> = ({
  children,
  className,
  ...rest
}) => (
  <motion.div
    initial="hidden"
    animate="visible"
    variants={staggerContainer}
    className={className}
    {...rest}
  >
    {children}
  </motion.div>
);

/** Individual stagger child item */
export const StaggerItem: React.FC<MotionWrapperProps> = ({
  children,
  className,
  ...rest
}) => (
  <motion.div
    variants={fadeInUp}
    transition={spring.gentle}
    className={className}
    {...rest}
  >
    {children}
  </motion.div>
);

/** Hover scale + shadow lift for cards */
export const HoverCard: React.FC<MotionWrapperProps> = ({
  children,
  className,
  ...rest
}) => (
  <motion.div
    whileHover={{ y: -4, scale: 1.015, transition: { ...spring.snappy } }}
    whileTap={{ scale: 0.985, transition: { duration: 0.1 } }}
    className={className}
    {...rest}
  >
    {children}
  </motion.div>
);

/** Floating animation (orbs, decorative elements) */
export const Float: React.FC<MotionWrapperProps & { amplitude?: number; duration?: number }> = ({
  children,
  className,
  amplitude = 12,
  duration = 6,
  ...rest
}) => (
  <motion.div
    animate={{
      y: [0, -amplitude, 0],
    }}
    transition={{
      duration,
      repeat: Infinity,
      ease: 'easeInOut',
    }}
    className={className}
    {...rest}
  >
    {children}
  </motion.div>
);

/** Pulse glow wrapper */
export const PulseGlow: React.FC<MotionWrapperProps> = ({
  children,
  className,
  ...rest
}) => (
  <motion.div
    animate={{
      opacity: [0.4, 1, 0.4],
      scale: [0.98, 1.02, 0.98],
    }}
    transition={{
      duration: 3,
      repeat: Infinity,
      ease: 'easeInOut',
    }}
    className={className}
    {...rest}
  >
    {children}
  </motion.div>
);

/** Animated counter number */
export const AnimatedNumber: React.FC<{
  value: number;
  className?: string;
}> = ({ value, className }) => (
  <motion.span
    key={value}
    initial={{ opacity: 0, y: 10 }}
    animate={{ opacity: 1, y: 0 }}
    exit={{ opacity: 0, y: -10 }}
    transition={spring.snappy}
    className={className}
  >
    {value}
  </motion.span>
);

/** Page wrapper with enter/exit transitions */
export const PageTransition: React.FC<{
  children: React.ReactNode;
  className?: string;
}> = ({ children, className }) => (
  <motion.div
    initial="initial"
    animate="enter"
    exit="exit"
    variants={pageTransition}
    transition={ease.smooth}
    className={className}
  >
    {children}
  </motion.div>
);

// Re-export framer primitives for convenience
export { motion, AnimatePresence };
