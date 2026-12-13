import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

export default function EmptyState({
  icon: Icon,
  text,
  hint,
  children,
}: {
  icon: LucideIcon;
  text: string;
  hint?: string;
  children?: ReactNode;
}) {
  return (
    <div className="card flex flex-col items-center px-8 py-16 text-center">
      <div className="mb-4 rounded-full bg-accent-50 p-4 text-accent-600 dark:bg-accent-600/15 dark:text-accent-100">
        <Icon className="h-7 w-7" aria-hidden />
      </div>
      <p className="max-w-md text-[15px]">{text}</p>
      {hint && (
        <span className="mt-4 rounded-full bg-zinc-100 px-3 py-1 text-xs font-medium muted dark:bg-zinc-800">
          {hint}
        </span>
      )}
      {children && <div className="mt-6">{children}</div>}
    </div>
  );
}
