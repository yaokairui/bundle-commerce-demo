import React from "react";

interface ReiconProps {
  size?: number | string;
  color?: string;
  weight?: "Outline" | "Filled";
  className?: string;
}

interface IconWrapperProps {
  icon: React.ComponentType<ReiconProps>;
  color?: string;
  weight?: "Outline" | "Filled";
  className?: string;
}

/**
 * 统一封装 Reicon 图标：
 * 严格遵循 DESIGN.md：本体 18px、线条 1.5px、外层 24px × 24px 透明外框。
 */
export function ReIcon({
  icon: IconComp,
  color = "currentColor",
  weight = "Outline",
  className = "",
}: IconWrapperProps) {
  return (
    <span className={`reicon-frame ${className}`} aria-hidden="true">
      <IconComp size={18} color={color} weight={weight} />
    </span>
  );
}
