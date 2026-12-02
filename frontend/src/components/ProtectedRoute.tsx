import { Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { Spinner } from "./common";

/** Blocks unauthenticated visitors; sends not-yet-onboarded users to onboarding first. */
export function ProtectedRoute({ requireOnboarded = true }: { requireOnboarded?: boolean }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <Spinner label="Opening your newspaper" />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (requireOnboarded && !user.onboarded) return <Navigate to="/onboarding" replace />;
  return <Outlet />;
}

/** Login/register are pointless when already signed in. */
export function GuestRoute() {
  const { user, loading } = useAuth();
  if (loading) return <Spinner />;
  if (user) return <Navigate to={user.onboarded ? "/app" : "/onboarding"} replace />;
  return <Outlet />;
}
