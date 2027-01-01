using System;
using System.IO;
using System.Security.Cryptography;

class Sign {
    static void Main(string[] args) {
        using (var rsa = new RSACryptoServiceProvider(3072)) {
            rsa.PersistKeyInCsp = false;
            if (args[0] == "generate") {
                using (var file = new StreamWriter(new FileStream(args[1], FileMode.CreateNew)))
                    file.Write(rsa.ToXmlString(true));
            } else {
                rsa.FromXmlString(File.ReadAllText(args[1]));
                if (args[0] == "public") Console.Write(rsa.ToXmlString(false));
                else if (args[0] == "sign")
                    File.WriteAllBytes(args[2]+".sig", rsa.SignData(File.ReadAllBytes(args[2]), "SHA256"));
                else throw new ArgumentException();
            }
        }
    }
}
