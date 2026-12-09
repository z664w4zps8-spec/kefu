import { useRoutes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { routes, publicRoutes } from './router'

export default function App() {
  const protectedContent = useRoutes(routes)
  const publicContent = useRoutes(publicRoutes)

  // 如果匹配到 protected 路由（有 Layout），包裹 Layout
  // 否则渲染 public 路由（登录页）
  return protectedContent ? <Layout>{protectedContent}</Layout> : publicContent
}
