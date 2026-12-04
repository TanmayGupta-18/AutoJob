import { Loader2 } from "lucide-react";

export interface LoadingStateProps {
  message?: string;
}

export function LoadingState({ message = "Loading..." }: LoadingStateProps) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="flex items-center justify-center gap-2.5 rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600"
    >
      <Loader2 className="h-4 w-4 animate-spin text-slate-500" aria-hidden="true" />
      <span>{message}</span>
    </div>
  );
}
