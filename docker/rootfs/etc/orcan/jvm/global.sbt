target := {
  val projectKey = baseDirectory.value.getCanonicalPath + ":" + thisProjectRef.value.project
  val hash = java.security.MessageDigest.getInstance("SHA-256")
    .digest(projectKey.getBytes(java.nio.charset.StandardCharsets.UTF_8))
    .map(byte => f"${byte & 0xff}%02x").mkString
  file(sys.env("ORCAN_SBT_BUILD_ROOT")) / hash
}
