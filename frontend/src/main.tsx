import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import { AuthProvider, RouterProvider, ToastProvider } from './state'
import './styles.css'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ToastProvider>
      <AuthProvider>
        <RouterProvider>
          <App />
        </RouterProvider>
      </AuthProvider>
    </ToastProvider>
  </React.StrictMode>,
)
