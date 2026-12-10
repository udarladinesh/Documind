import { Navigate, Outlet } from 'react-router-dom';
import { FullPageLoader } from '../components/common/Spinner';
import { useAuth } from '../hooks/useAuth';

export function GuestRoute() {
  const { isAuthenticated, isLoading } = useAuth();

  if (isLoading) {
    return <FullPageLoader message="Checking authentication..." />;
  }

  if (isAuthenticated) {
    return <Navigate to="/dashboard" replace />;
  }

  return <Outlet />;
}
