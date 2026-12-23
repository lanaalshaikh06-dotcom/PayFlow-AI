import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { I18nextProvider } from 'react-i18next';
import { createBrowserRouter, Navigate, RouterProvider } from 'react-router';
import i18n from '@/i18n';
import { AppShell } from '@/layouts/AppShell';
import { OperationsPage } from '@/pages/OperationsPage';
import { PlannedModulePage } from '@/pages/PlannedModulePage';
import { SupportChatPage } from '@/pages/SupportChatPage';
import './index.css';

const router = createBrowserRouter([
  {
    path: '/',
    element: <AppShell />,
    children: [
      { index: true, element: <SupportChatPage /> },
      { path: 'operations', element: <OperationsPage /> },
      {
        path: 'transactions',
        element: <PlannedModulePage moduleKey="transactions" />,
      },
      {
        path: 'complaints',
        element: <PlannedModulePage moduleKey="complaints" />,
      },
      {
        path: 'agent-activity',
        element: <PlannedModulePage moduleKey="agentActivity" />,
      },
      { path: '*', element: <Navigate to="/" replace /> },
    ],
  },
]);

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <I18nextProvider i18n={i18n}>
      <RouterProvider router={router} />
    </I18nextProvider>
  </StrictMode>,
);
