import React from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider, useAuth } from './lib/auth';
import Layout from './components/Layout';
import Login from './pages/Login';
import Dashboard from './pages/Dashboard';
import ReviewQueue from './pages/ReviewQueue';
import ReviewItemDetail from './pages/ReviewItemDetail';
import NewEntry from './pages/NewEntry';
import Submissions from './pages/Submissions';
import AuditLog from './pages/AuditLog';
import Transparency from './pages/Transparency';

function ProtectedRoute({ children, roles }: { children: React.ReactNode; roles?: string[] }) {
  const { user, loading } = useAuth();
  if (loading) return <div className="min-h-screen flex items-center justify-center text-muted text-sm">Loading…</div>;
  if (!user) return <Navigate to="/login" replace />;
  if (roles && !roles.includes(user.role)) return <Navigate to="/" replace />;
  return <>{children}</>;
}

export default function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/transparency" element={<Transparency />} />
        <Route
          element={
            <ProtectedRoute>
              <Layout />
            </ProtectedRoute>
          }
        >
          <Route path="/" element={<Dashboard />} />
          <Route path="/review-queue" element={<ReviewQueue />} />
          <Route path="/review-queue/:id" element={<ReviewItemDetail />} />
          <Route path="/new-entry" element={<NewEntry />} />
          <Route path="/submissions" element={<Submissions />} />
          <Route
            path="/audit-log"
            element={
              <ProtectedRoute roles={['approver', 'central_admin']}>
                <AuditLog />
              </ProtectedRoute>
            }
          />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AuthProvider>
  );
}
