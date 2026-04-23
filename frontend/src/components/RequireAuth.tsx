import { Navigate } from 'react-router-dom'
import { getToken } from '../auth'

export default function RequireAuth({ children }: { children: React.ReactNode }) {
  return getToken() ? <>{children}</> : <Navigate to="/admin/login" replace />
}
