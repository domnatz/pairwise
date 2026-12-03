import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { clsx } from "clsx";
import type { ComponentProps } from "react";

const variants = cva("button", {
  variants: {
    variant: {
      primary: "button-primary",
      outline: "button-outline",
      ghost: "button-ghost",
      danger: "button-danger",
      light: "button-light",
    },
  },
  defaultVariants: { variant: "primary" },
});

export function Button({
  asChild,
  className,
  variant,
  ...props
}: ComponentProps<"button"> &
  VariantProps<typeof variants> & { asChild?: boolean }) {
  const Component = asChild ? Slot : "button";
  return (
    <Component className={clsx(variants({ variant }), className)} {...props} />
  );
}
