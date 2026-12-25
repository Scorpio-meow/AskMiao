import { Suspense, lazy } from 'react';
import { createBrowserRouter, RouterProvider, Navigate } from 'react-router-dom';
import Layout from './components/Layout';
import PageError from './components/PageError';
import { PrivateRoute, AdminRoute, PublicRoute } from './components/PrivateRoute';
const Chat = lazy(() => import('./pages/Chat'));
const AdminDashboard = lazy(() => import('./pages/AdminDashboard'));
const Documents = lazy(() => import('./pages/Documents'));
const AiTools = lazy(() => import('./pages/AiTools'));
const LoginPage = lazy(() => import('./pages/LoginPage'));
const RegisterPage = lazy(() => import('./pages/RegisterPage'));
const VerifyEmailPage = lazy(() => import('./pages/VerifyEmailPage'));
const ProfilePage = lazy(() => import('./pages/ProfilePage'));
function withSuspense(element) {
  return <Suspense fallback={null}>{element}</Suspense>;
}
const router = createBrowserRouter([
  {
    path: '/login',
    element: <PublicRoute element={withSuspense(<LoginPage />)} />,
    errorElement: <PageError />,
  },
  {
    path: '/register',
    element: withSuspense(<RegisterPage />),
    errorElement: <PageError />,
  },
  {
    path: '/verify-email',
    element: withSuspense(<VerifyEmailPage />),
    errorElement: <PageError />,
  },
  {
    path: '/',
    element: <Layout />,
    errorElement: <PageError />,
    children: [
      { index: true, element: <Navigate to="/chat" replace /> },
      {
        path: 'chat/:conversationId?',
        errorElement: <PageError />,
        element: <PrivateRoute element={withSuspense(<Chat />)} />,
      },
      {
        path: 'tools',
        errorElement: <PageError />,
        element: <AdminRoute element={withSuspense(<AiTools />)} />,
      },
      {
        path: 'documents',
        errorElement: <PageError />,
        element: <AdminRoute element={withSuspense(<Documents />)} />,
      },
      {
        path: 'profile',
        errorElement: <PageError />,
        element: <PrivateRoute element={withSuspense(<ProfilePage />)} />,
      },
      {
        path: 'admin',
        errorElement: <PageError />,
        element: <AdminRoute element={withSuspense(<AdminDashboard />)} />,
      },
    ],
  },
]);
function App() {
  return (
    <RouterProvider
      router={router}
      future={{
        v7_startTransition: true,
        v7_relativeSplatPath: true,
      }}
    />
  );
}
export default App;